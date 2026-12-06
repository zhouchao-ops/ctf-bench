"""Build a self-contained ZIP for Qiming task or session run records.

The import/export page intentionally covers configuration data only.  This
module packages records for the API endpoint:

    GET /api/agent/tasks/{id}/export          # one turn
    GET /api/agent/tasks/{id}/export?chain=true  # the whole session chain

Contents:

    tasks/<id>/task.json        task metadata (prompt, result, status, times)
    tasks/<id>/activity.jsonl   UI-facing event stream
    tasks/<id>/terminal.log     human-readable terminal transcript
    tasks/<id>/raw.jsonl        raw Claude Code JSONL stream
    tasks/<id>/tool-run-ids.json
    tasks/<id>/tool-runs/*      stdout/stderr linked to this task
    tool-runs/*                 same files at the archive root
    runs.json                   runs table rows linked to the exported tasks
    session.json                only for a chain export: turn order
    manifest.json
    README.txt
"""

from __future__ import annotations

import json
import re
import zipfile
from datetime import datetime, timezone
from pathlib import Path

from server.task_report import report_pair

RUN_ID_RE = re.compile(r"\b[0-9a-f]{32}\b")
TASK_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")

README = """Qiming run-record export
=========================

report.md / report.html     Human-readable task/session summary with numbered
                            steps, tool arguments and tool results.  Open
                            report.html in a browser for collapsible details.
tasks/<id>/task.json        Task metadata: prompt, result, status, model,
                            timestamps, session id, exit code.
tasks/<id>/activity.jsonl   UI-facing event stream (thinking / acting / tool /
                            submission).
tasks/<id>/terminal.log     Human-readable terminal transcript.
tasks/<id>/raw.jsonl        Raw Claude Code JSONL stream.
tasks/<id>/tool-run-ids.json
                            Tool run IDs found in this task's logs.
tasks/<id>/tool-runs/*      stdout/stderr for those linked tool runs.
tool-runs/*                 The same tool outputs at the archive root.
runs.json                   runs-table rows for the linked tool runs.
session.json                Chain export only: root id and ordered turns.
manifest.json               Export metadata.

A chain export contains one tasks/<id> directory per turn of the conversation.
The archive contains prompts, tool arguments, tool output, and may contain API
tokens, benchmark tokens or flag values.  Treat it as sensitive.
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def linked_run_ids(task_dir: Path, task_id: str) -> list[str]:
    found: set[str] = set()
    for suffix in (".activity", ".terminal", ".log"):
        path = task_dir / (task_id + suffix)
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        found.update(RUN_ID_RE.findall(text))
    return sorted(found)


def session_chain(tasks: list[dict], task: dict) -> list[dict]:
    """Return the root of ``task`` plus all descendant turns, oldest first."""
    by_id = {
        str(item.get("id")): item for item in tasks if item.get("id") is not None
    }
    target = str(task.get("id") or "")
    if target and target not in by_id:
        by_id[target] = task

    root = by_id.get(target, task)
    seen: set[str] = set()
    while True:
        root_id = str(root.get("id") or "")
        parent_id = root.get("parent_id")
        if not parent_id or str(parent_id) not in by_id or root_id in seen:
            break
        seen.add(root_id)
        root = by_id[str(parent_id)]

    children: dict[str, list[dict]] = {}
    for item in by_id.values():
        parent_id = str(item.get("parent_id") or "")
        children.setdefault(parent_id, []).append(item)

    chain: list[dict] = []
    visited: set[str] = set()
    stack = [root]
    while stack:
        current = stack.pop()
        current_id = str(current.get("id") or "")
        if current_id in visited:
            continue
        visited.add(current_id)
        chain.append(current)
        stack.extend(children.get(current_id, []))
    chain.sort(key=lambda item: item.get("created_at") or "")
    return chain


def _add_task(
    archive: zipfile.ZipFile,
    data_dir: Path,
    task: dict,
    include_raw: bool,
    included: list[str],
) -> tuple[list[str], int]:
    task_id = str(task.get("id") or "").strip()
    if not TASK_ID_RE.fullmatch(task_id):
        raise ValueError("invalid task id")
    task_dir = data_dir / "claude-tasks"
    run_dir = data_dir / "run-output"
    ids = linked_run_ids(task_dir, task_id)
    tool_files = 0

    def add_bytes(name: str, data: str) -> None:
        archive.writestr(name, data)
        included.append(name)

    add_bytes(
        f"tasks/{task_id}/task.json",
        json.dumps(task, ensure_ascii=False, indent=2),
    )
    for suffix, name in (
        (".activity", "activity.jsonl"),
        (".terminal", "terminal.log"),
        (".log", "raw.jsonl"),
    ):
        if suffix == ".log" and not include_raw:
            continue
        source = task_dir / (task_id + suffix)
        if source.is_file():
            relative = f"tasks/{task_id}/{name}"
            archive.write(source, relative)
            included.append(relative)

    add_bytes(
        f"tasks/{task_id}/tool-run-ids.json",
        json.dumps(ids, ensure_ascii=False, indent=2),
    )
    for run_id in ids:
        for suffix in (".stdout", ".stderr"):
            source = run_dir / (run_id + suffix)
            if not source.is_file():
                continue
            relative = f"tasks/{task_id}/tool-runs/{run_id}{suffix}"
            archive.write(source, relative)
            included.append(relative)
            tool_files += 1
    return ids, tool_files


def _add_root_tool_runs(
    archive: zipfile.ZipFile,
    data_dir: Path,
    ids: set[str],
    included: list[str],
) -> int:
    run_dir = data_dir / "run-output"
    count = 0
    for run_id in sorted(ids):
        for suffix in (".stdout", ".stderr"):
            source = run_dir / (run_id + suffix)
            if not source.is_file():
                continue
            relative = f"tool-runs/{run_id}{suffix}"
            if relative in included:
                continue
            archive.write(source, relative)
            included.append(relative)
            count += 1
    return count


def build_task_zip(
    data_dir: Path,
    task: dict,
    runs: list[dict],
    output: Path,
    include_raw: bool = True,
) -> dict:
    data_dir = Path(data_dir)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    included: list[str] = []

    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        archive.writestr("README.txt", README)
        included.append("README.txt")
        markdown, html_text, _ = report_pair(
            data_dir, [task], root_id=str(task.get("id") or "")
        )
        archive.writestr("report.md", markdown)
        archive.writestr("report.html", html_text)
        included.extend(["report.md", "report.html"])
        ids, tool_files = _add_task(archive, data_dir, task, include_raw, included)
        id_set = set(ids)
        tool_files += _add_root_tool_runs(archive, data_dir, id_set, included)
        linked_runs = [run for run in runs if str(run.get("id") or "") in id_set]
        archive.writestr(
            "runs.json", json.dumps(linked_runs, ensure_ascii=False, indent=2)
        )
        included.append("runs.json")
        manifest = {
            "format": "qiming-task-export",
            "version": 1,
            "exported_at": utc_now(),
            "task_id": str(task.get("id") or ""),
            "title": task.get("title", ""),
            "status": task.get("status", ""),
            "run_count": len(linked_runs),
            "tool_run_files": tool_files,
            "include_raw": include_raw,
            "files": included,
        }
        archive.writestr(
            "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2)
        )
    return manifest


def build_session_zip(
    data_dir: Path,
    tasks: list[dict],
    runs: list[dict],
    output: Path,
    root_id: str | None = None,
    include_raw: bool = True,
) -> dict:
    tasks = [task for task in tasks if TASK_ID_RE.fullmatch(str(task.get("id") or ""))]
    if not tasks:
        raise ValueError("no valid tasks in session")
    data_dir = Path(data_dir)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    included: list[str] = []
    all_ids: set[str] = set()
    tool_files = 0

    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        archive.writestr("README.txt", README)
        included.append("README.txt")
        markdown, html_text, _ = report_pair(
            data_dir, tasks, root_id=root_id or str(tasks[0].get("id") or "")
        )
        archive.writestr("report.md", markdown)
        archive.writestr("report.html", html_text)
        included.extend(["report.md", "report.html"])
        for task in tasks:
            ids, count = _add_task(archive, data_dir, task, include_raw, included)
            all_ids.update(ids)
            tool_files += count
        tool_files += _add_root_tool_runs(archive, data_dir, all_ids, included)
        linked_runs = [run for run in runs if str(run.get("id") or "") in all_ids]

        session = {
            "root_id": root_id or str(tasks[0].get("id") or ""),
            "task_count": len(tasks),
            "tasks": [
                {
                    "turn": index + 1,
                    "id": str(task.get("id") or ""),
                    "title": task.get("title", ""),
                    "status": task.get("status", ""),
                    "parent_id": task.get("parent_id"),
                    "created_at": task.get("created_at"),
                    "finished_at": task.get("finished_at"),
                }
                for index, task in enumerate(tasks)
            ],
        }
        for name, payload in (
            ("session.json", session),
            ("runs.json", linked_runs),
        ):
            archive.writestr(name, json.dumps(payload, ensure_ascii=False, indent=2))
            included.append(name)

        manifest = {
            "format": "qiming-session-export",
            "version": 1,
            "exported_at": utc_now(),
            "root_id": session["root_id"],
            "task_ids": [task["id"] for task in session["tasks"]],
            "task_count": len(tasks),
            "run_count": len(linked_runs),
            "tool_run_files": tool_files,
            "include_raw": include_raw,
            "files": included,
        }
        archive.writestr(
            "manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2)
        )
    return manifest
