"""The branded client surface. Legacy runtime routes remain compatible."""

import os
import tempfile
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask

from server.agent_events import display_text, read_activity
from server.claude_tasks import TERMINAL, TaskInput, group_sessions
from server.task_export import build_session_zip, build_task_zip, session_chain
from server.task_report import report_pair


class AgentTaskInput(BaseModel):
    title: str = Field(default="", max_length=120)
    prompt: str = Field(min_length=1, max_length=65536)
    max_turns: int = Field(default=0, ge=0, le=1000)


def public_task(task):
    return {
        key: display_text(value) if isinstance(value, str) else value
        for key, value in task.items()
        if key not in {"launch_command", "model", "output"}
    }


async def _run_rows(manager):
    """Read runs-table rows without depending on a specific row factory."""
    try:
        cursor = await manager.store.db.execute("PRAGMA table_info(runs)")
        columns = [row[1] for row in await cursor.fetchall()]
        if not columns:
            return []
        cursor = await manager.store.db.execute(
            "SELECT " + ", ".join(columns) + " FROM runs ORDER BY rowid"
        )
        return [dict(zip(columns, row)) for row in await cursor.fetchall()]
    except Exception:
        return []


def router(manager):
    api = APIRouter(prefix="/api/agent")

    @api.get("/status")
    async def status():
        info = manager.info()
        return {
            "available": info["available"],
            "configured": info["configured"],
            "name": "启明",
            "model": display_text(info.get("model", "")),
            "startup_error": display_text(info["startup_error"]),
        }

    @api.get("/tasks")
    async def listing(limit: int = Query(100, ge=1, le=100), offset: int = Query(0, ge=0)):
        rows = group_sessions(await manager.store.entities("claude_task"))
        return {
            "items": [
                public_task({k: v for k, v in row.items() if k not in {"prompt", "result"}})
                for row in rows[offset : offset + limit]
            ],
            "total": len(rows),
        }

    @api.post("/tasks", status_code=201)
    async def create(body: AgentTaskInput):
        if not manager.info()["available"]:
            raise HTTPException(503, "智能体运行环境尚未就绪")
        if not manager.info()["configured"]:
            raise HTTPException(503, "请在设置 → 模型服务中填写 API Key 并选择模型")
        return public_task(await manager.create(TaskInput(**body.model_dump(), mode="batch")))

    @api.get("/tasks/{id}")
    async def detail(id: str):
        return public_task(await manager.get(id))

    @api.delete("/tasks/{id}")
    async def delete_task(id: str):
        return await manager.delete(id)

    @api.post("/tasks/{id}/cancel")
    async def cancel(id: str):
        return public_task(await manager.cancel(id))

    @api.post("/tasks/{id}/continue", status_code=201)
    async def followup(id: str, body: AgentTaskInput):
        previous = await manager.get(id)
        if previous["status"] not in TERMINAL:
            raise HTTPException(409, "请等待当前任务结束后继续对话")
        return public_task(
            await manager.create(
                TaskInput(
                    title=body.title or previous["title"],
                    prompt=body.prompt,
                    max_turns=body.max_turns,
                    mode="batch",
                ),
                previous=previous,
            )
        )

    @api.get("/tasks/{id}/activity")
    async def activity(id: str, after: int = Query(0, ge=0)):
        task = await manager.get(id)
        result = read_activity(manager.directory / (task["id"] + ".activity"), after)
        return {
            **result,
            "status": task["status"],
            "done": task["status"] in TERMINAL and manager.active_id != id,
        }

    @api.get("/tasks/{id}/export")
    async def export_task(
        id: str,
        raw: bool = Query(True),
        chain: bool = Query(False),
        format: str = Query("zip"),
    ):
        task = await manager.get(id)
        root_id = str(task["id"])
        if chain:
            tasks = session_chain(await manager.store.entities("claude_task"), task)
            root_id = str(tasks[0].get("id") or task["id"]) if tasks else root_id
        else:
            tasks = [task]

        fmt = format.strip().lower()
        if fmt not in {"zip", "md", "html"}:
            raise HTTPException(422, "format 必须是 zip、md 或 html")
        if fmt in {"md", "html"}:
            markdown, html_text, _ = report_pair(
                manager.settings.data_dir, tasks, root_id=root_id
            )
            text = markdown if fmt == "md" else html_text
            media_type = (
                "text/markdown; charset=utf-8"
                if fmt == "md"
                else "text/html; charset=utf-8"
            )
            return Response(
                text,
                media_type=media_type,
                headers={
                    "Content-Disposition": (
                        f'attachment; filename="qiming-report-{root_id}.{fmt}"'
                    )
                },
            )

        runs = await _run_rows(manager)
        handle, name = tempfile.mkstemp(prefix="qiming-export-", suffix=".zip")
        os.close(handle)
        path = Path(name)
        try:
            if chain:
                build_session_zip(
                    manager.settings.data_dir,
                    tasks,
                    runs,
                    path,
                    root_id=root_id,
                    include_raw=raw,
                )
            else:
                build_task_zip(
                    manager.settings.data_dir,
                    task,
                    runs,
                    path,
                    include_raw=raw,
                )
        except Exception as exc:  # noqa: BLE001 - surface as an API error
            path.unlink(missing_ok=True)
            raise HTTPException(500, f"导出失败: {exc}") from exc
        filename = (
            f"qiming-session-{root_id}.zip"
            if chain
            else f"qiming-task-{task['id']}.zip"
        )
        return FileResponse(
            path,
            media_type="application/zip",
            filename=filename,
            background=BackgroundTask(lambda: path.unlink(missing_ok=True)),
        )

    return api
