#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
case "${1:-}" in
  ""|--build-only) ;;
  *) echo '用法: ./scripts/start-container.sh [--build-only]' >&2; exit 2 ;;
esac
./scripts/setup.sh >/dev/null
mkdir -p data workspace
python3 scripts/prepare_data.py
files='-f compose.qiming.yaml'
if [ -f compose.export.yaml ]; then
  files="$files -f compose.export.yaml"
fi
compose() { docker compose --env-file .env $files "$@"; }
echo '正在准备内置工具和追加依赖，已有镜像层会自动复用…'
compose build toolbox-base
compose build toolbox
# Do not mount live data during checks or start a second API process.
compose run --rm --no-deps --entrypoint python toolbox /app/scripts/check_tools.py
if [ "${1:-}" = '--build-only' ]; then
  echo '镜像及工具检查完成，现有服务未切换。'
  exit 0
fi
compose up -d --no-build --wait --wait-timeout 120 toolbox
echo '启明容器已启动。查看日志：docker compose -f compose.qiming.yaml logs --tail=80 toolbox'
