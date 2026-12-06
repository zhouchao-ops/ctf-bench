#!/usr/bin/env python3
"""Start one persistent host worker for this Compose project."""

import os
import subprocess
import sys
from pathlib import Path

from dotenv import dotenv_values

project = Path(__file__).resolve().parent.parent
config = dotenv_values(project / ".env")
if not config.get("KALI_WORKER_TOKEN"):
    raise SystemExit("请先在 .env 配置独立的 KALI_WORKER_TOKEN，并更新 toolbox 服务")
directory = project / "data"
directory.mkdir(exist_ok=True, mode=0o700)
pidfile = directory / "worker.pid"
if pidfile.exists():
    try:
        os.kill(int(pidfile.read_text()), 0)
        raise SystemExit("Worker 已运行")
    except (ProcessLookupError, ValueError):
        pass
with (directory / "worker.log").open("ab") as log:
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "server.evaluation_worker",
            "--project",
            str(project),
            "--url",
            f"http://127.0.0.1:{config.get('PORT', '8765')}",
        ],
        cwd=project,
        stdin=subprocess.DEVNULL,
        stdout=log,
        stderr=log,
        start_new_session=True,
    )
pidfile.write_text(str(process.pid))
print(f"Worker 已启动：{process.pid}；日志：data/worker.log")
