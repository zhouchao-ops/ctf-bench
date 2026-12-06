#!/usr/bin/env python3
"""Explicit, bounded Claude Code proposal generator. Never publishes candidates."""

import argparse
import json
import os
import signal
import subprocess
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = [
    "evolution_context",
    "toolbox_environment",
    "toolbox_install_dependencies",
    "evolution_propose",
    "evolution_evaluate",
    "experience_search",
    "experience_propose",
]


def request(url, token, path, body=None):
    payload = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url.rstrip("/") + "/api/evolution/agent" + path,
        payload,
        {"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as response:
        return json.load(response)


def generate(url, token, target, budget, turns, executable="claude"):
    with tempfile.TemporaryDirectory(prefix="toolbox-evolve-") as directory:
        config = Path(directory) / "mcp.json"
        config.write_text(
            json.dumps(
                {
                    "mcpServers": {
                        "kali-toolbox": {
                            "type": "http",
                            "url": url.rstrip("/") + "/mcp",
                            "headers": {"Authorization": "Bearer ${KALI_MCP_TOKEN}"},
                        }
                    }
                }
            )
        )
        prompt = (ROOT / "integrations/claude/skills/toolbox-evolve/SKILL.md").read_text()
        prompt += "\n仅处理下面 JSON 指定的问题。最多提交一个候选。\n" + json.dumps(target)
        # MCP allowlist + dontAsk denies other MCP tools; built-in filesystem/shell tools disabled.
        command = [
            executable,
            "-p",
            "--output-format",
            "json",
            "--no-session-persistence",
            "--strict-mcp-config",
            "--mcp-config",
            str(config),
            "--setting-sources",
            "",
            "--tools",
            "",
            "--permission-mode",
            "dontAsk",
            "--allowedTools",
            ",".join("mcp__kali-toolbox__" + name for name in TOOLS),
            "--max-turns",
            str(turns),
            "--max-budget-usd",
            str(budget),
            prompt,
        ]
        env = {k: v for k, v in os.environ.items() if not k.startswith("KALI_")}
        env["KALI_MCP_TOKEN"] = token
        with tempfile.TemporaryFile() as output:
            process = subprocess.Popen(
                command,
                cwd=directory,
                env=env,
                stdout=output,
                stderr=output,
                start_new_session=True,
            )
            try:
                code = process.wait(timeout=300)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
                raise RuntimeError("Claude 改进任务超过 300 秒") from None
            output.seek(0)
            result = output.read(65536).decode(errors="replace")
        if code:
            raise RuntimeError(f"Claude 改进任务退出码 {code}；请检查登录、版本与预算")
        return result.replace(token, "[redacted]")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--tool")
    group.add_argument("--watch", action="store_true")
    parser.add_argument(
        "--url", default=os.environ.get("KALI_TOOLBOX_URL", "http://localhost:8765")
    )
    parser.add_argument("--max-jobs", type=int, default=3)
    parser.add_argument("--max-turns", type=int, default=8)
    parser.add_argument("--budget-usd", type=float, default=1.0, help="每个问题的调用预算")
    parser.add_argument("--idle-seconds", type=int, default=60)
    args = parser.parse_args()
    if (
        not 1 <= args.max_jobs <= 20
        or not 1 <= args.max_turns <= 20
        or not 0 < args.budget_usd <= 20
    ):
        parser.error("jobs/turns 须为 1–20；单次预算须为 0–20 美元")
    if not 1 <= args.idle_seconds <= 3600:
        parser.error("idle-seconds 须为 1–3600")
    token = os.environ.get("KALI_MCP_TOKEN")
    if not token:
        parser.error("需要 KALI_MCP_TOKEN")
    if args.tool:
        print(generate(args.url, token, {"tool": args.tool}, args.budget_usd, args.max_turns))
        return
    idle_until = time.monotonic() + args.idle_seconds
    for _ in range(args.max_jobs):
        issue = request(args.url, token, "/issues/claim", {})
        while not issue and time.monotonic() < idle_until:
            time.sleep(5)
            issue = request(args.url, token, "/issues/claim", {})
        if not issue:
            break
        try:
            result = generate(args.url, token, issue, args.budget_usd, args.max_turns)
            request(
                args.url,
                token,
                f"/issues/{issue['id']}/complete",
                {"note": result[:2000] or "分析完成"},
            )
            print(f"{issue['id']}: analyzed", flush=True)
        except Exception:
            # Leave 'analyzing' for explicit operator retry; never spin on a failing paid call.
            print(f"{issue['id']}: 分析中断，请在面板重试", flush=True)
            raise
        idle_until = time.monotonic() + args.idle_seconds


if __name__ == "__main__":
    main()
