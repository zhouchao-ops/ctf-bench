import json
import subprocess
import sys
import time
from pathlib import Path

root = Path("/tmp/db-fixture")
root.mkdir(exist_ok=True)
processes = []


def call(value, expected=0):
    out = subprocess.run(
        [sys.executable, "/app/tools/db_client.py"],
        input=json.dumps(value),
        text=True,
        capture_output=True,
        timeout=15,
    )
    assert out.returncode == expected, (out.returncode, out.stdout, out.stderr)
    return out.stdout


try:
    processes.append(
        subprocess.Popen(
            [
                "redis-server",
                "--port",
                "16379",
                "--bind",
                "127.0.0.1",
                "--save",
                "",
                "--appendonly",
                "no",
                "--requirepass",
                "fixture-only",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    )
    init = subprocess.run(
        [
            "mariadb-install-db",
            "--no-defaults",
            "--datadir=" + str(root / "mysql"),
            "--auth-root-authentication-method=normal",
            "--skip-test-db",
        ],
        capture_output=True,
        text=True,
    )
    assert init.returncode == 0, init.stderr
    processes.append(
        subprocess.Popen(
            [
                "mariadbd",
                "--no-defaults",
                "--datadir=" + str(root / "mysql"),
                "--socket=" + str(root / "mysql.sock"),
                "--pid-file=" + str(root / "mysql.pid"),
                "--port=13306",
                "--bind-address=127.0.0.1",
                "--skip-log-bin",
            ],
            stdout=subprocess.DEVNULL,
            stderr=open(root / "mysql.log", "w"),
        )
    )
    for _ in range(50):
        ready = subprocess.run(
            [
                "mariadb-admin",
                "--no-defaults",
                "--protocol=tcp",
                "-h127.0.0.1",
                "-P13306",
                "-uroot",
                "ping",
            ],
            capture_output=True,
        )
        if ready.returncode == 0:
            break
        time.sleep(0.2)
    else:
        raise AssertionError((root / "mysql.log").read_text())
    mysql = call(
        {
            "scheme": "mysql",
            "port": "13306",
            "command": (
                "CREATE DATABASE fixture; USE fixture; CREATE TABLE t(value VARCHAR(50)); "
                "INSERT INTO t VALUES ('native client'); SELECT value FROM t; "
                "SELECT 2+3 AS total;"
            ),
        }
    )
    assert "native client" in mysql and "5" in mysql, mysql
    redis = call(
        {
            "scheme": "redis",
            "port": "16379",
            "password": "fixture-only",
            "command": 'SELECT 2; SET key "hello; world"; GET key',
        }
    )
    assert redis == "OK\nOK\nhello; world\n", repr(redis)
    assert (
        call(
            {
                "scheme": "redis",
                "port": "16379",
                "password": "fixture-only",
                "database": "2",
                "command": "GET key",
            }
        )
        == "hello; world\n"
    )
    call({"scheme": "mysql", "port": "13306", "command": "not_sql;"}, 1)
    call(
        {
            "scheme": "redis",
            "port": "16379",
            "password": "fixture-only",
            "command": "NOT_A_COMMAND",
        },
        1,
    )
    call({"scheme": "redis", "port": "1", "command": "PING"}, 1)
    call({"scheme": "mysql", "port": "1", "command": "SELECT 1;"}, 1)
    print(
        "PASS: native MySQL query/result/error; Redis authentication/session/database/quoting/error"
    )
finally:
    for process in processes:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
