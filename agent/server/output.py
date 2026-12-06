"""Bounded on-disk stdout/stderr with small in-memory previews."""

import asyncio
import codecs
import io
import re
from pathlib import Path

from server.models import RunResult


def output_path(root: Path, run_id: str, stream: str) -> Path:
    if not re.fullmatch(r"[0-9a-f]{32}", run_id) or stream not in {"stdout", "stderr"}:
        raise ValueError("无效输出标识")
    return root / f"{run_id}.{stream}"


def read_output(root, run_id, stream, offset, limit, final, fallback=""):
    path = output_path(root, run_id, stream)
    with path.open("rb") if path.exists() else io.BytesIO(fallback.encode()) as file:
        size = file.seek(0, 2)
        if offset > size:
            raise ValueError("偏移量超过已保存的输出")
        file.seek(offset)
        data = file.read(limit)
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    text = decoder.decode(data, final=final and offset + len(data) >= size)
    pending, _ = decoder.getstate()
    next_offset = offset + len(data) - len(pending)
    return {
        "text": text,
        "next_offset": next_offset,
        "available_bytes": size,
        "eof": final and next_offset >= size,
    }


class Capture:
    def __init__(self, root, run_id, preview_limit, log_limit):
        self.root, self.id = root, run_id
        self.preview_limit, self.log_limit = preview_limit, log_limit
        self.buffers = [bytearray(), bytearray()]
        self.counts = [0, 0]
        self.saved = [0, 0]
        self.dirty = False
        self.incomplete = False
        self.files = []

    async def open(self):
        self.root.mkdir(parents=True, exist_ok=True)
        for name in ("stdout", "stderr"):
            self.files.append(output_path(self.root, self.id, name).open("wb"))

    async def append(self, index, chunk):
        self.counts[index] += len(chunk)
        self.buffers[index].extend(chunk)
        if len(self.buffers[index]) > self.preview_limit:
            del self.buffers[index][: -self.preview_limit]
        keep = chunk[: max(0, self.log_limit - self.saved[index])]
        if keep:

            def write():
                self.files[index].write(keep)
                self.files[index].flush()

            await asyncio.to_thread(write)
            self.saved[index] += len(keep)
        self.dirty = True

    async def read(self, index, stream):
        while chunk := await stream.read(65536):
            await self.append(index, chunk)

    def result(self, status, duration, exit_code=None):
        return RunResult(
            id=self.id,
            status=status,
            stdout=self.buffers[0].decode(errors="replace"),
            stderr=self.buffers[1].decode(errors="replace"),
            duration_ms=duration,
            exit_code=exit_code,
            truncated=any(count > self.preview_limit for count in self.counts),
            stdout_bytes=self.counts[0],
            stderr_bytes=self.counts[1],
            stdout_offset=max(0, self.counts[0] - len(self.buffers[0])),
            stderr_offset=max(0, self.counts[1] - len(self.buffers[1])),
            output_truncated=self.incomplete
            or any(count > self.log_limit for count in self.counts),
        )

    async def close(self):
        for file in self.files:
            await asyncio.to_thread(file.close)
