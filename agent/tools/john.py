"""调用 John the Ripper 破解哈希文件或查看已破解结果。

format 为 auto 时交给 John 自动识别；32 位十六进制摘要容易被识别成 LM，
此时应显式指定 raw-md5 等格式，破解与查看要用同一个格式。

每次破解使用独立会话名：被超时中断后会留下 .rec，同名会话再次启动会询问
是否恢复，无人值守时会一直挂住。结果仍然写入 HOME 下的 pot，john_show 可见。
"""

import argparse
import subprocess
import sys
from secrets import token_hex

TIMEOUT = 1740


def emit(data, err: bool = False) -> None:
    if not data:
        return
    text = data.decode("utf-8", "replace") if isinstance(data, bytes) else data
    (sys.stderr if err else sys.stdout).write(text)


def main() -> int:
    parser = argparse.ArgumentParser(description="John 破解与结果查看")
    parser.add_argument("--file", required=True)
    parser.add_argument("--wordlist", default="")
    parser.add_argument("--format", dest="hash_format", default="auto")
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()

    argv = ["john", "--show"] if args.show else ["john", f"--session=run-{token_hex(4)}"]
    if not args.show:
        if not args.wordlist:
            print("破解需要提供字典路径", file=sys.stderr)
            return 2
        argv.append(f"--wordlist={args.wordlist}")
    if args.hash_format != "auto":
        argv.append(f"--format={args.hash_format}")
    argv.append(args.file)

    try:
        result = subprocess.run(
            argv, capture_output=True, text=True, errors="replace", timeout=TIMEOUT
        )
    except FileNotFoundError:
        print("未找到 john，请先安装 john 软件包", file=sys.stderr)
        return 1
    except subprocess.TimeoutExpired as exc:
        emit(exc.stdout)
        emit(exc.stderr, err=True)
        print(f"\n[破解未在 {TIMEOUT} 秒内结束，已破解的结果保存在 John 的 pot 文件中]")
        return 0

    emit(result.stdout)
    emit(result.stderr, err=True)
    if not args.show:
        print("[用 john_show 查看已破解的口令]")
    return 0


if __name__ == "__main__":
    sys.exit(main())
