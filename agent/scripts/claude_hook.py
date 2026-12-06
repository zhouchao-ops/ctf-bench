#!/usr/bin/env python3
"""Claude Code hooks: per-agent attribution and best-effort bounded telemetry."""

import hashlib
import json
import os
import re
import sys
import urllib.request

PREFIX = "mcp__kali-toolbox__"
RESERVED = ("evolution_", "experience_", "knowledge_", "toolbox_")


def process(payload, environ):
    event = payload.get("hook_event_name", "")
    tool = payload.get("tool_name", "")
    regular = tool.startswith(PREFIX) and not tool.removeprefix(PREFIX).startswith(RESERVED)
    context = {
        "session_id": str(payload.get("session_id") or "unknown")[:128],
        "agent_id": str(payload.get("agent_id") or "main")[:128],
        "task_id": environ.get("KALI_TASK_ID") or "main",
        "tool_call_id": str(payload.get("tool_use_id") or "")[:128],
    }
    output = None
    if event == "PreToolUse" and regular:
        arguments = dict(payload.get("tool_input") or {})
        arguments["_context"] = context
        output = {"hookSpecificOutput": {"hookEventName": event, "updatedInput": arguments}}
    if not regular and event != "SubagentStop":
        return output, None
    if event == "PreToolUse":
        return output, None
    response = payload.get("tool_response") or {}
    if isinstance(response, dict) and (
        response.get("isError")
        or response.get("is_error")
        or response.get("status") in {"failed", "timeout"}
    ):
        event = "PostToolUseFailure"
    # Never upload transcripts, tool inputs or arbitrary stdout. Errors are capped and redacted.
    error = payload.get("error") or (response.get("stderr") if isinstance(response, dict) else "")
    summary = str(error or event)[:4000]
    for key, value in environ.items():
        if value and re.search(r"TOKEN|SECRET|PASSWORD|API_KEY", key):
            summary = summary.replace(value, "[redacted]")
    summary = re.sub(
        r"(?i)(bearer\s+|(?:password|token|secret|api[_-]?key)\s*[=:]\s*)[^\s,;]+",
        r"\1[redacted]",
        summary,
    )
    event_id = hashlib.sha256(
        json.dumps([context, event, tool, summary], sort_keys=True).encode()
    ).hexdigest()
    record = {
        "id": event_id,
        "event": event,
        "tool": tool,
        "summary": summary,
        **{key: value for key, value in context.items() if key != "task_id"},
    }
    return output, record


def main():
    try:
        raw = sys.stdin.read(1_048_577)
        if len(raw) > 1_048_576:
            return
        output, record = process(json.loads(raw), os.environ)
        if output:
            print(json.dumps(output), flush=True)
        token = os.environ.get("KALI_MCP_TOKEN")
        if record and token:
            url = os.environ.get("KALI_TOOLBOX_URL", "http://localhost:8765").rstrip("/")
            request = urllib.request.Request(
                url + "/api/events",
                json.dumps(record).encode(),
                {"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            )
            with urllib.request.urlopen(request, timeout=2) as response:
                response.read(1024)
    except Exception:
        # Hooks must never interrupt the user's primary work or print secrets.
        print("toolbox hook: context/event unavailable", file=sys.stderr)


if __name__ == "__main__":
    main()
