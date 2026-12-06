#!/usr/bin/env python3
"""Opt-in installer; preserves unrelated project hooks and settings."""

import argparse
import json
import shlex
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def install(project):
    directory = project / ".claude"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "settings.local.json"
    value = json.loads(path.read_text()) if path.exists() else {}
    hooks = value.setdefault("hooks", {})
    command = "python3 " + shlex.quote(str(ROOT / "scripts/claude_hook.py"))
    for event in ("PreToolUse", "PostToolUse", "PostToolUseFailure", "SubagentStop"):
        entries = hooks.setdefault(event, [])
        if any(
            hook.get("command") == command for entry in entries for hook in entry.get("hooks", [])
        ):
            continue
        entry = {"hooks": [{"type": "command", "command": command, "timeout": 5}]}
        if event != "SubagentStop":
            entry["matcher"] = "mcp__kali-toolbox__.*"
        entries.append(entry)
    temp = path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")
    temp.replace(path)
    target = directory / "skills/toolbox-evolve/SKILL.md"
    source = ROOT / "integrations/claude/skills/toolbox-evolve/SKILL.md"
    if target.exists() and target.read_text() != source.read_text():
        print(f"保留现有 Skill：{target}")
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source.read_text())
    print(f"已合并 Hooks：{path}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.cwd())
    install(parser.parse_args().project.resolve())
