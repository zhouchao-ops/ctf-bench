#!/usr/bin/env sh
set -eu
qiming_root="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$qiming_root"
mkdir -p deployment
if [ -f deployment/preview.pid ] && kill -0 "$(cat deployment/preview.pid)" 2>/dev/null; then
  echo "启明服务已在运行；请先确认旧进程已停止。"
  exit 1
fi
if [ -d web/dist-next ]; then
  if [ -d web/dist ]; then
    mv web/dist "deployment/web-before-model-$(date +%Y%m%d-%H%M%S)-$$"
  fi
  mv web/dist-next web/dist
fi
set --
if [ -f deployment/model.env ]; then
  set -- --env-file deployment/model.env
fi
nohup "$qiming_root/.venv/bin/python" -m uvicorn server.app:create_app --factory "$@" \
  --host "${QIMING_HOST:-127.0.0.1}" --port "${QIMING_PORT:-8876}" \
  > deployment/server.log 2>&1 < /dev/null &
qiming_pid=$!
echo "$qiming_pid" > deployment/preview.pid
echo "启明服务 PID: $qiming_pid，日志：deployment/server.log"
