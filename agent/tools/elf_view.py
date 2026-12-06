"""查看 ELF 文件结构，把视图名映射为 readelf 参数。"""

import argparse
import subprocess
import sys

VIEWS = {
    "header": "-h",
    "sections": "-S",
    "segments": "-l",
    "symbols": "-s",
    "dynamic": "-d",
    "relocations": "-r",
    "notes": "-n",
    "all": "-a",
}


def main() -> int:
    parser = argparse.ArgumentParser(description="查看 ELF 结构")
    parser.add_argument("--path", required=True)
    parser.add_argument("--view", choices=sorted(VIEWS), default="header")
    args = parser.parse_args()

    try:
        result = subprocess.run(
            ["readelf", "-W", VIEWS[args.view], args.path],
            capture_output=True,
            text=True,
            errors="replace",
            timeout=240,
        )
    except OSError as exc:
        print(f"无法执行 readelf: {exc}", file=sys.stderr)
        return 1
    sys.stdout.write(result.stdout)
    if result.returncode != 0:
        sys.stderr.write(result.stderr or f"readelf 退出码 {result.returncode}\n")
    return result.returncode


if __name__ == "__main__":
    sys.exit(main())
