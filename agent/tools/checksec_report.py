"""用 pwntools 读取 ELF 的架构与保护机制，输出 JSON。"""

import argparse
import json
import sys


def flag(value):
    return None if value is None else bool(value)


def main() -> int:
    parser = argparse.ArgumentParser(description="检测 ELF 保护机制")
    parser.add_argument("--path", required=True)
    args = parser.parse_args()

    try:
        from pwn import ELF, context
    except ImportError:
        print("未安装 pwntools：请安装 python3-pwntools 或改用 python_run", file=sys.stderr)
        return 2

    context.log_level = "error"
    try:
        elf = ELF(args.path, checksec=False)
        # checksec() 会计算并缓存保护属性；log_level 已压到 error，不会打印表格。
        elf.checksec()
    except Exception as exc:  # pwntools 对非 ELF 文件抛出自身异常类型
        print(f"无法解析 ELF: {exc}", file=sys.stderr)
        return 1

    print(
        json.dumps(
            {
                "file": args.path,
                "arch": elf.arch,
                "bits": elf.bits,
                "endian": elf.endian,
                "canary": flag(getattr(elf, "canary", None)),
                "nx": flag(getattr(elf, "nx", None)),
                "pie": flag(getattr(elf, "pie", None)),
                "relro": getattr(elf, "relro", None),
                "fortify": flag(getattr(elf, "fortify", None)),
            },
            indent=2,
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
