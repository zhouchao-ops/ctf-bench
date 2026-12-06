"""One bounded QEMU/GDB session per call, using a private Unix socket."""

import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from bin_run import SYSROOT, command, resolve_target, stdin_bytes
from process_run import run


def main():
    child = None
    try:
        values = json.load(sys.stdin)
        timeout = float(values.get("timeout", 30))
        if not 1 <= timeout <= 300:
            raise ValueError("timeout 范围 1..300 秒")
        debugger = shutil.which("gdb-multiarch")
        if not debugger:
            raise ValueError("缺少 gdb-multiarch")
        argv = command(
            values["path"],
            values.get("arguments", ""),
            "qemu_x86_64",
            values.get("sysroot", SYSROOT),
        )
        with tempfile.TemporaryDirectory(prefix="gdb-", dir="/tmp") as directory:
            endpoint = str(Path(directory) / "q.sock")
            script = Path(directory) / "commands.gdb"
            script.write_text(
                "set pagination off\nset confirm off\n"
                "set architecture i386:x86-64\nset disassembly-flavor intel\n"
                f"target remote {endpoint}\n"
                + values.get("commands", "info registers\nx/10i $pc")
                + "\n"
            )
            with tempfile.TemporaryFile() as source:
                source.write(stdin_bytes(values))
                source.seek(0)
                started = time.monotonic()
                child = subprocess.Popen([argv[0], "-g", endpoint, *argv[1:]], stdin=source)
                while not Path(endpoint).exists():
                    if child.poll() is not None:
                        raise ValueError(f"QEMU 启动失败：{child.returncode}")
                    if time.monotonic() - started > min(10, timeout):
                        raise ValueError("QEMU 调试端点启动超时")
                    time.sleep(0.02)
                # User GDB commands execute inside the same restricted container as all tools.
                return run(
                    [
                        debugger,
                        "-q",
                        "-nx",
                        "-batch",
                        "-iex",
                        "set auto-load off",
                        "-iex",
                        "set sysroot " + str(Path(values.get("sysroot", SYSROOT)).resolve()),
                        "-x",
                        str(script),
                        "--",
                        str(resolve_target(values["path"])),
                    ],
                    timeout=max(0.1, timeout - (time.monotonic() - started)),
                )
    except (OSError, KeyError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    finally:
        if child is not None:
            if child.poll() is None:
                child.kill()
            child.wait()


if __name__ == "__main__":
    sys.exit(main())
