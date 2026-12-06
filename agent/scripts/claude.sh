#!/usr/bin/env sh
# Compatibility entry point: user-facing interaction now belongs to Qiming.
set -eu
exec "$(dirname "$0")/qiming.sh" "$@"
