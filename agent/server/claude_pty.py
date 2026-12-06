"""Unix PTY transport. Bytes are relayed unchanged to the browser terminal."""

import asyncio
import errno
import fcntl
import os
import pty
import struct
import sys
import termios
from pathlib import Path


class PtyProcess:
    def __init__(self):
        self.master = None
        self.process = None
        self.write_lock = asyncio.Lock()

    async def start(self, args, env, cwd, cols=120, rows=32):
        master, slave = pty.openpty()
        self.master = master
        try:
            self.resize(cols, rows)
            os.set_blocking(master, False)
            self.process = await asyncio.create_subprocess_exec(
                sys.executable,
                str(Path(__file__).with_name("pty_exec.py")),
                *args,
                env=env,
                cwd=cwd,
                stdin=slave,
                stdout=slave,
                stderr=slave,
                start_new_session=True,
            )
        except BaseException:
            self.close()
            raise
        finally:
            os.close(slave)
        return self.process

    def resize(self, cols, rows):
        if self.master is not None:
            fcntl.ioctl(self.master, termios.TIOCSWINSZ, struct.pack("HHHH", rows, cols, 0, 0))

    async def ready(self, write=False):
        loop = asyncio.get_running_loop()
        fd = self.master
        if fd is None:
            return
        future = loop.create_future()

        def notify():
            if not future.done():
                future.set_result(None)

        (loop.add_writer if write else loop.add_reader)(fd, notify)
        try:
            await future
        finally:
            (loop.remove_writer if write else loop.remove_reader)(fd)

    async def read(self):
        while self.master is not None:
            try:
                return os.read(self.master, 32768)
            except BlockingIOError:
                await self.ready()
            except OSError as exc:
                if exc.errno in (errno.EIO, errno.EBADF):
                    return b""
                raise
        return b""

    async def write(self, data):
        async with self.write_lock:
            view = memoryview(data)
            while view and self.master is not None:
                try:
                    view = view[os.write(self.master, view) :]
                except BlockingIOError:
                    await self.ready(write=True)

    def close(self):
        if self.master is not None:
            os.close(self.master)
            self.master = None
