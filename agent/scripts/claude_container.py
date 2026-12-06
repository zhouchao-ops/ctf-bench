#!/usr/bin/env python3
"""Enable the task manager and launch the MCP service."""

import os
import sys

if __name__ == "__main__":
    os.environ["KALI_CLAUDE_ENABLED"] = "1"
    os.chdir("/app")
    os.execv(sys.executable, [sys.executable, "-m", "server"])
