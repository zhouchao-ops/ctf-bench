#!/usr/bin/env python3
"""Preview/apply published Skill/Agent artifacts; refuses to overwrite local edits."""

import argparse
import hashlib
import json
import os
import re
import urllib.request
from pathlib import Path


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def sync(project, artifacts, apply=False):
    root = project / ".claude"
    manifest = root / "toolbox-artifacts.json"
    old = json.loads(manifest.read_text()) if manifest.exists() else {}
    wanted = {}
    for item in artifacts:
        kind, name = item["kind"], item["target"]
        if kind not in {"skill", "agent"} or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", name):
            raise ValueError("无效产物标识")
        path = f"skills/{name}/SKILL.md" if kind == "skill" else f"agents/{name}.md"
        wanted[path] = item["content"]["markdown"]
    for relative in old:
        if not re.fullmatch(
            r"(?:skills/[a-z][a-z0-9_]{0,63}/SKILL\.md|agents/[a-z][a-z0-9_]{0,63}\.md)", relative
        ):
            raise ValueError("无效同步清单")
    actions = []
    for relative in sorted(set(old) | set(wanted)):
        path = root / relative
        if not path.resolve().is_relative_to(root.resolve()):
            raise ValueError("同步目标不能通过符号链接越界")
        present = path.read_text() if path.exists() else None
        next_value = wanted.get(relative)
        if present == next_value:
            continue
        if present is not None and digest(present) != old.get(relative):
            raise ValueError(f"存在用户编辑，未写入：{relative}")
        actions.append((relative, next_value))
    for relative, content in actions:
        print(f"{'删除' if content is None else '更新'} {relative}")
        if apply:
            path = root / relative
            if content is None:
                path.unlink(missing_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                temp = path.with_suffix(".tmp")
                temp.write_text(content)
                temp.replace(path)
    if apply:
        root.mkdir(parents=True, exist_ok=True)
        temp = manifest.with_suffix(".tmp")
        temp.write_text(json.dumps({k: digest(v) for k, v in wanted.items()}, indent=2))
        temp.replace(manifest)
    return actions


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, default=Path.cwd())
    parser.add_argument(
        "--url", default=os.environ.get("KALI_TOOLBOX_URL", "http://localhost:8765")
    )
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    token = os.environ.get("KALI_MCP_TOKEN")
    if not token:
        parser.error("需要 KALI_MCP_TOKEN")
    request = urllib.request.Request(
        args.url.rstrip("/") + "/api/evolution/agent/artifacts",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        artifacts = json.load(response)
    sync(args.project.resolve(), artifacts, args.apply)
