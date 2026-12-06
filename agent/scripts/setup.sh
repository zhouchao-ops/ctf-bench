#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p workspace
python3 scripts/setup_env.py
printf '配置已就绪。运行 docker compose up -d --build\n面板：http://localhost:8765\n工作台可直接访问，无需登录；MCP 与 Worker 继续使用各自令牌\n'
