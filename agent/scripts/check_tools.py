#!/usr/bin/env python3
"""Offline readiness gate for all shipped tools; does not scan or invoke targets."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server.registry import Registry  # noqa: E402
from server.tool_readiness import readiness  # noqa: E402


def main():
    tools = Registry.parse((ROOT / "config/tools.yaml").read_text())
    failed = []
    for tool in tools:
        status = readiness(tool)
        if not status["available"]:
            failed.append(tool.name)
            print(f"{tool.name}: {'；'.join(status['unavailable_reasons'])}", file=sys.stderr)
    print(f"内置工具检查：{len(tools) - len(failed)}/{len(tools)} 就绪", flush=True)
    return bool(failed)


if __name__ == "__main__":
    sys.exit(main())
