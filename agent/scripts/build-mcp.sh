#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo '用法: ./scripts/build-mcp.sh [镜像名] [docker build 参数...]'
  echo '默认镜像: kali-toolbox-toolbox:latest'
  echo '构建变量: KALI_MIRROR、EXTRA_PACKAGES、PWN_EXTRA'
  exit 0
fi
image="${1:-kali-toolbox-toolbox:latest}"
if [[ $# -gt 0 ]]; then shift; fi
docker build --file "$root/Dockerfile" --tag "$image" \
  --build-arg "KALI_MIRROR=${KALI_MIRROR:-http://http.kali.org/kali}" \
  --build-arg "EXTRA_PACKAGES=${EXTRA_PACKAGES:-}" \
  --build-arg "PWN_EXTRA=${PWN_EXTRA:-}" "$@" "$root"
