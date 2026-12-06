"""Disposable structured runtime for UI/CLI integration tests; no model or tools."""

import json
import sys
import time

prompt = sys.stdin.read()


def emit(event):
    print(json.dumps(event, ensure_ascii=False), flush=True)
    time.sleep(0.8)


def tool(name, id, arguments=None):
    emit(
        {
            "type": "assistant",
            "message": {
                "content": [{"type": "tool_use", "name": name, "id": id, "input": arguments or {}}]
            },
        }
    )


emit(
    {
        "type": "system",
        "subtype": "init",
        "message": "Claude Code Anthropic test banner",
        "session_id": sys.argv[sys.argv.index("--session-id") + 1],
    }
)
if prompt == "wait":
    time.sleep(60)
emit(
    {
        "type": "stream_event",
        "event": {"content_block": {"type": "thinking"}, "type": "content_block_start"},
    }
)
emit(
    {
        "type": "stream_event",
        "event": {"delta": {"type": "text_delta", "text": "已读取测试指令，正在规划验证步骤。"}},
    }
)
tool("Read", "read")
tool("knowledge_search", "hint")
tool("http_request", "work")
tool("Bash", "submit", {"command": "curl https://practice.invalid/openapi/v1/challenges/submit"})
emit(
    {
        "type": "user",
        "message": {
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "submit",
                    "content": json.dumps({"correct": True}),
                }
            ]
        },
    }
)
emit(
    {
        "type": "result",
        "result": "本地联调完成：已验证任务事件与数字人状态同步。",
        "is_error": False,
    }
)
