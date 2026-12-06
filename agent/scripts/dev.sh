#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")/.."
exec .venv/bin/uvicorn server.app:create_app --factory --host 127.0.0.1 --port 8765 --reload
