"""Native/QEMU binary execution with argv, stdin and streamed output."""

import argparse
import base64
import json
import os
import platform
import shlex
import shutil
import sys
from pathlib import Path

from process_run import run

SYSROOT = "/usr/x86_64-linux-gnu"


def resolve_target(path):
    candidate = Path(path)
    if not candidate.is_absolute() and not candidate.exists():
        candidate = Path(os.environ.get("TOOLBOX_INPUT_DIR", "/workspace")) / candidate
    return candidate.resolve(strict=True)


def command(path, arguments="", engine="auto", sysroot=SYSROOT):
    target = resolve_target(path)
    if not target.is_file():
        raise ValueError("目标必须是文件")
    with target.open("rb") as source:
        header = source.read(20)
    x64 = header[:6] == b"\x7fELF\x02\x01" and header[18:20] == b"\x3e\x00"
    if engine == "auto":
        engine = (
            "qemu_x86_64" if x64 and platform.machine() not in {"x86_64", "AMD64"} else "native"
        )
    argv = [str(target), *shlex.split(arguments)]
    if engine == "qemu_x86_64":
        if not x64:
            raise ValueError("qemu_x86_64 需要 little-endian x86-64 ELF")
        binary = shutil.which("qemu-x86_64") or shutil.which("qemu-x86_64-static")
        if not binary:
            raise ValueError("缺少 qemu-x86_64，请安装 qemu-user")
        prefix = Path(sysroot).resolve(strict=True)
        if not prefix.is_dir():
            raise ValueError("sysroot 必须是目录")
        return [binary, "-L", str(prefix), *argv]
    if engine != "native":
        raise ValueError("未知执行引擎")
    if not os.access(target, os.X_OK):
        target.chmod(target.stat().st_mode | 0o100)
    return argv


def stdin_bytes(values):
    encoding = values.get("stdin_encoding", "escaped")
    data = values.get("stdin", "")
    if encoding == "base64":
        return base64.b64decode(data, validate=True)
    if encoding == "hex":
        return bytes.fromhex(data)
    if encoding == "escaped":
        data = data.replace("\\n", "\n").replace("\\t", "\t")
    elif encoding != "text":
        raise ValueError("未知标准输入编码")
    return data.encode()


def main():
    try:
        if len(sys.argv) == 1:
            values = json.load(sys.stdin)
        else:
            parser = argparse.ArgumentParser()
            parser.add_argument("--path", required=True)
            parser.add_argument("--arguments", default="")
            parser.add_argument("--stdin", default="")
            parser.add_argument("--stdin-encoding", default="escaped")
            parser.add_argument("--timeout", type=float, default=10)
            parser.add_argument("--engine", default="auto")
            parser.add_argument("--sysroot", default=SYSROOT)
            values = vars(parser.parse_args())
        argv = command(
            values["path"],
            values.get("arguments", ""),
            values.get("engine", "auto"),
            values.get("sysroot", SYSROOT),
        )
        return run(argv, stdin_bytes(values), values.get("timeout", 10))
    except (ValueError, OSError, KeyError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
