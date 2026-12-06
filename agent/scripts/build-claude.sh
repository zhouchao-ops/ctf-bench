#!/usr/bin/env bash
set -euo pipefail
root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo '用法: ./scripts/build-claude.sh [镜像名] [docker build 参数...]'
  echo '默认镜像: kali-toolbox-claude:latest；先构建 MCP 基础镜像'
  echo '构建变量: MCP_BASE_IMAGE、BUILD_MCP_BASE=0（复用基础镜像）、CLAUDE_CODE_VERSION'
  exit 0
fi
image="${1:-kali-toolbox-claude:latest}"
if [[ $# -gt 0 ]]; then shift; fi
base="${MCP_BASE_IMAGE:-kali-toolbox-toolbox:latest}"
if [[ "${BUILD_MCP_BASE:-1}" == "1" ]]; then
  "$root/scripts/build-mcp.sh" "$base" "$@"
elif [[ "${BUILD_MCP_BASE:-1}" != "0" ]]; then
  echo 'BUILD_MCP_BASE 只接受 0 或 1' >&2
  exit 2
fi
docker build --file "$root/Dockerfile.claude" --tag "$image" \
  --build-arg "MCP_BASE_IMAGE=$base" \
  --build-arg "CLAUDE_CODE_VERSION=${CLAUDE_CODE_VERSION:-2.1.285}" "$@" "$root"
