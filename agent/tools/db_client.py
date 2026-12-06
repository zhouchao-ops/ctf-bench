"""Thin stdin-JSON adapter to the distribution's MariaDB and Redis clients."""

import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile


def redis_input(text):
    # Split statements before shlex removes quote information (quoted ';' is data).
    statements, current, quote, escaped = [], [], None, False
    for char in text:
        if escaped:
            current.append(char)
            escaped = False
        elif char == "\\" and quote != "'":
            current.append(char)
            escaped = True
        elif char in {"'", '"'}:
            current.append(char)
            quote = None if quote == char else char if quote is None else quote
        elif char in {";", "\n"} and quote is None:
            statements.append("".join(current))
            current = []
        else:
            current.append(char)
    statements.append("".join(current))

    # Redis CLI accepts C-style quoted strings; JSON escaping differs for Unicode.
    def encode(value):
        return (
            '"'
            + "".join(
                "\\" + c
                if c in {'"', "\\"}
                else f"\\x{ord(c):02x}"
                if ord(c) < 32 or ord(c) == 127
                else c
                for c in value
            )
            + '"'
        )

    return "".join(
        " ".join(encode(v) for v in shlex.split(s)) + "\n" for s in statements if s.strip()
    )


def invocation(values):
    scheme = values.get("scheme", "mysql")
    if scheme not in {"mysql", "redis"}:
        raise ValueError("scheme 必须为 mysql 或 redis")
    port = int(values.get("port") or (6379 if scheme == "redis" else 3306))
    if not 1 <= port <= 65535:
        raise ValueError("端口必须介于 1 和 65535")
    host, user = values.get("host", "localhost"), values.get("user", "")
    password, database = values.get("password", ""), values.get("database", "")
    env = os.environ.copy()
    env.pop("MYSQL_PWD", None)
    env.pop("REDISCLI_AUTH", None)
    if scheme == "mysql":
        binary = shutil.which("mariadb") or shutil.which("mysql")
        args = [
            "--no-defaults",
            "--protocol=TCP",
            f"--host={host}",
            f"--port={port}",
            f"--user={user or 'root'}",
            "--connect-timeout=15",
            "--batch",
            "--raw",
            "--quick",
            "--unbuffered",
            "--binary-mode",
        ]
        if database:
            args.append(f"--database={database}")
        env["MYSQL_PWD"] = password
        payload = values["command"] + "\n"
    else:
        binary = shutil.which("redis-cli")
        args = ["--json", "-e", "-h", host, "-p", str(port)]
        if user:
            args.extend(["--user", user])
        if password:
            env["REDISCLI_AUTH"] = password
        if database:
            if not str(database).isdigit():
                raise ValueError("Redis database 必须为非负整数")
            args.extend(["-n", str(database)])
        payload = redis_input(values["command"])
    if not binary:
        raise ValueError("缺少原生客户端，请安装 mariadb-client / redis-tools 依赖")
    return [binary, *args], payload, env


def main():
    try:
        args, payload, env = invocation(json.load(sys.stdin))
        if "--json" in args:
            # redis-cli ignores -e in stdin interactive mode. JSON distinguishes server
            # errors (unquoted error:...) from ordinary strings that happen to start ERR.
            # A temporary stdin file avoids pipe deadlocks for large command batches.
            failed = False
            with tempfile.TemporaryFile() as source:
                source.write(payload.encode())
                source.seek(0)
                with subprocess.Popen(
                    args, stdin=source, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env
                ) as child:
                    for line in child.stdout:
                        try:
                            value = json.loads(line.decode(errors="replace"))
                            print(
                                value
                                if isinstance(value, str)
                                else json.dumps(value, ensure_ascii=False),
                                flush=True,
                            )
                        except ValueError:
                            failed = True
                            print(
                                line.decode(errors="replace").rstrip(), file=sys.stderr, flush=True
                            )
                    code = child.wait()
            return code or int(failed)
        # Inherit stdout/stderr so Runner can persist and stream output as it arrives.
        return subprocess.run(args, input=payload.encode(), env=env, check=False).returncode
    except (OSError, ValueError, KeyError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
