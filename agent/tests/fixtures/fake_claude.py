"""Disposable process used only by the opt-in console UI test server."""

import json
import os
import sys
import time

prompt = sys.stdin.read()
for text in ["开始执行\n", "正在处理任务\n"]:
    print(
        json.dumps(
            {"type": "stream_event", "event": {"delta": {"type": "text_delta", "text": text}}}
        ),
        flush=True,
    )
    time.sleep(0.5)
if prompt == "wait":
    time.sleep(60)
print(
    json.dumps(
        {
            "type": "result",
            "result": "任务结果："
            + prompt
            + "; memory="
            + os.environ.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY", ""),
            "is_error": False,
        }
    ),
    flush=True,
)
