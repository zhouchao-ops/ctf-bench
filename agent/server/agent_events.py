"""Provider-neutral presentation events, derived from structured runtime messages.

The UI never consumes the provider's terminal escape sequences or system banners.
Submission outcomes require a structured response from a submission tool.
"""

import json
import re

from server.store import utcnow


def display_text(value):
    text = str(value or "")
    text = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", text)
    text = re.sub(r"(?i)claude(?:[- ]code)?|anthropic", "启明", text)
    return text


class ActivityWriter:
    def __init__(self, path):
        self.path = path
        self.tools = {}
        self.submissions = set()
        self.submission_state = None
        self.streamed = False
        self.partial_text = ""
        self.last_text = ""
        self.state = "reading"

    def emit(self, state, kind, text="", tool=""):
        self.state = state
        event = {
            "at": utcnow(),
            "state": state,
            "kind": kind,
            "text": display_text(text)[:16000],
            "tool": display_text(tool),
        }
        with self.path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(event, ensure_ascii=False) + "\n")

    def tool(self, block):
        name = block.get("name", "")
        if not isinstance(name, str):
            return
        self.tools[block.get("id", "")] = name
        lower = name.lower()
        arguments = json.dumps(block.get("input", {}), ensure_ascii=False).lower()
        if ("submit" in lower and "flag" in lower) or "/challenges/submit" in arguments:
            self.submissions.add(block.get("id", ""))
        if "/challenges/hint" in arguments:
            lower += " hint"
        elif "/challenges" in arguments and "/challenges/" not in arguments:
            lower += " read"
        state = (
            "hint"
            if any(x in lower for x in ("hint", "knowledge", "experience", "search"))
            else (
                "reading"
                if any(x in lower for x in ("read", "get_task", "challenge", "glob"))
                else "acting"
            )
        )
        self.emit(state, "tool", "正在调用工具", name)

    def result(self, block):
        name = self.tools.get(block.get("tool_use_id"), "")
        content = block.get("content", "")
        # Only a submission tool's machine-readable result can assert flag success.
        if block.get("tool_use_id") in self.submissions and not block.get("is_error"):
            if isinstance(content, list):
                content = "\n".join(str(x.get("text", "")) for x in content if isinstance(x, dict))
            # Decode runner and HTTP envelopes, never infer acceptance from prose.
            for _ in range(5):
                if isinstance(content, str):
                    try:
                        content = json.loads(content)
                    except ValueError:
                        content = None
                if not isinstance(content, dict) or any(
                    key in content for key in ("accepted", "correct")
                ):
                    break
                nested = next(
                    (
                        content[key]
                        for key in ("stdout", "body", "data", "result")
                        if key in content
                    ),
                    None,
                )
                if nested is None:
                    break
                content = nested
            if isinstance(content, dict):
                accepted = content.get("accepted", content.get("correct", content.get("success")))
                if accepted is True or (
                    accepted is None and content.get("status") in {"accepted", "correct", "success"}
                ):
                    self.submission_state = "success"
                    self.emit("success", "submission", "Flag 校验通过", name)
                    return
                if accepted is False or content.get("status") in {
                    "rejected",
                    "incorrect",
                    "failed",
                }:
                    self.submission_state = "failure"
                    self.emit("failure", "submission", "Flag 校验未通过，正在调整方案", name)
                    return
        if block.get("is_error"):
            self.emit("thinking", "warning", "工具返回异常，正在重新分析", name)
        else:
            self.emit("thinking", "status", "已收到工具结果，正在分析", name)

    def consume(self, event):
        if not isinstance(event, dict):
            return
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "status":
            if event.get("status") == "compacting":
                self.emit("thinking", "status", "正在压缩上下文，保留任务要点")
        elif kind == "system" and event.get("subtype") == "compact_boundary":
            self.emit("thinking", "status", "上下文压缩完成，继续处理任务")
        elif kind == "stream_event":
            item = event.get("event", {})
            if not isinstance(item, dict):
                return
            block = item.get("content_block", {})
            if item.get("type") == "content_block_start" and isinstance(block, dict):
                if block.get("type") == "thinking":
                    self.emit("thinking", "status", "正在分析解题路径")
            delta = item.get("delta", {})
            if isinstance(delta, dict) and delta.get("type") == "text_delta":
                self.streamed = True
                self.partial_text = (self.partial_text + delta.get("text", ""))[-262144:]
                self.emit("thinking", "text", delta.get("text", ""))
        elif kind in {"assistant", "user"}:
            message = event.get("message", {})
            blocks = message.get("content", []) if isinstance(message, dict) else []
            if not isinstance(blocks, list):
                return
            for block in blocks:
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "tool_use":
                    self.tool(block)
                elif block.get("type") == "tool_result":
                    self.result(block)
                elif block.get("type") == "text" and kind == "assistant" and not self.streamed:
                    self.emit("thinking", "text", block.get("text", ""))
            if kind == "assistant":
                self.last_text = (
                    self.partial_text
                    if self.streamed
                    else "".join(
                        str(block.get("text", ""))
                        for block in blocks
                        if isinstance(block, dict) and block.get("type") == "text"
                    )
                )
                self.streamed = False
                self.partial_text = ""
        elif kind == "result":
            if event.get("is_error"):
                self.emit(
                    "idle",
                    "warning",
                    event.get("result") or "；".join(event.get("errors", [])) or "模型调用未完成",
                )
                return
            # The runtime repeats its final answer in the result envelope.
            if self.last_text and str(event.get("result", "")).strip() == self.last_text.strip():
                return
            self.emit(
                self.submission_state or "idle",
                "result",
                event.get("result") or "本轮执行结束",
            )


def read_activity(path, after=0, limit=200):
    items = []
    position = after
    if path.exists():
        with path.open("rb") as source:
            source.seek(min(after, path.stat().st_size))
            for _ in range(limit):
                line = source.readline()
                if not line or not line.endswith(b"\n"):
                    break
                position = source.tell()
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                items.append({**item, "id": position})
    return {"items": items, "cursor": position}
