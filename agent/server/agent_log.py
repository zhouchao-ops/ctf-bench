"""Bounded raw event logs; rotation never stops a valid long-running session."""

import json


class RollingLog:
    def __init__(self, path, limit):
        self.path, self.limit, self.file = path, limit, None
        self.rotated = False

    def __enter__(self):
        self.file = self.path.open("wb")
        return self

    def write(self, line):
        if len(line) > self.limit:
            line = (
                json.dumps(
                    {
                        "type": "log_notice",
                        "message": "大型事件仅保存在原生会话中",
                        "original_bytes": len(line),
                    },
                    ensure_ascii=False,
                )
                + "\n"
            ).encode()
        if self.file.tell() and self.file.tell() + len(line) > self.limit:
            self.file.close()
            previous = self.path.with_suffix(".log.1")
            if previous.exists():
                previous.replace(self.path.with_suffix(".log.2"))
            self.path.replace(previous)
            self.file = self.path.open("wb")
            self.rotated = True
        self.file.write(line)
        self.file.flush()

    def __exit__(self, *_):
        self.file.close()
