"""用 objdump、radare2 或 GDB 反汇编指定函数或地址，并限制输出行数。"""

import argparse
import subprocess
import sys

ENGINES = ("objdump", "radare2", "gdb")


def command(engine: str, path: str, target: str) -> list[str]:
    if engine == "objdump":
        argv = ["objdump", "-d", "-M", "intel"]
        if target:
            argv.append(f"--disassemble={target}")
        return [*argv, path]
    if engine == "radare2":
        # r2 6 在函数线性长度与基本块之和不一致时会拒绝 pdf，pdr 是其推荐替代。
        command = f"aa; s {target}; pdr" if target else "aa; pdr"
        return [
            "radare2",
            "-q",
            "-e",
            "scr.color=0",
            "-e",
            "bin.relocs.apply=true",
            "-c",
            command,
            path,
        ]
    return [
        "gdb",
        "-q",
        "-batch",
        "-ex",
        f"file {path}",
        "-ex",
        "set disassembly-flavor intel",
        "-ex",
        f"disassemble {target}" if target else "disassemble",
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="反汇编")
    parser.add_argument("--path", required=True)
    parser.add_argument("--engine", choices=ENGINES, default="objdump")
    parser.add_argument("--target", default="")
    parser.add_argument("--count", type=int, default=200)
    args = parser.parse_args()

    try:
        result = subprocess.run(
            command(args.engine, args.path, args.target),
            capture_output=True,
            text=True,
            errors="replace",
            timeout=840,
        )
    except OSError as exc:
        print(f"无法执行 {args.engine}: {exc}", file=sys.stderr)
        return 1
    lines = result.stdout.splitlines()
    for line in lines[: args.count]:
        print(line)
    if len(lines) > args.count:
        print(f"\n[输出已截断：共 {len(lines)} 行，仅显示前 {args.count} 行]")
    if result.returncode != 0 or not lines:
        detail = result.stderr.strip() or f"{args.engine} 退出码 {result.returncode}"
        print(f"[{args.engine} 未返回反汇编结果] {detail}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
