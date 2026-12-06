#!/usr/bin/env python3
"""Validate the baked toolchain on every container boot, then run as toolbox."""

import os
import sys
from pathlib import Path

from check_tools import main

if main():
    raise SystemExit("工具依赖不完整，请重新运行 ./scripts/start-container.sh 自动构建安装")
Path(os.environ.get("HOME", "/home/toolbox")).mkdir(parents=True, exist_ok=True)
os.execvp(sys.argv[1], sys.argv[1:])
