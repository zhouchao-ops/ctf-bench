import asyncio
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import aiosqlite

from server.output import output_path


def utcnow() -> str:
    return datetime.now(UTC).isoformat()


class Store:
    def __init__(self, path: Path, limit: int, output_limit=65536):
        self.path, self.limit = path, limit
        self.logs_dir = path.parent / "run-output"
        self.output_limit = output_limit

    async def open(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = await aiosqlite.connect(self.path)
        self.db.row_factory = aiosqlite.Row
        await self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=NORMAL;
            PRAGMA busy_timeout=5000;
            CREATE TABLE IF NOT EXISTS runs (
                id TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL,
                source TEXT NOT NULL, status TEXT NOT NULL, started_at TEXT NOT NULL,
                duration_ms INTEGER, arguments TEXT NOT NULL, result TEXT,
                parent_id TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_runs_started ON runs(started_at DESC);
            CREATE TABLE IF NOT EXISTS entities (
                kind TEXT NOT NULL, id TEXT NOT NULL, body TEXT NOT NULL,
                PRIMARY KEY(kind,id)
            );
        """)
        # 旧库补列：运行记录归属到任务，便于按 Agent 隔离与回收。
        info = await self.db.execute("PRAGMA table_info(runs)")
        columns = {row[1] for row in await info.fetchall()}
        if "task" not in columns:
            await self.db.execute(
                "ALTER TABLE runs ADD COLUMN task TEXT NOT NULL DEFAULT 'default'"
            )
        for name, default in (("revision", ""), ("trace", "{}")):
            if name not in columns:
                await self.db.execute(
                    f"ALTER TABLE runs ADD COLUMN {name} TEXT NOT NULL DEFAULT '{default}'"
                )
        cursor = await self.db.execute(
            "SELECT id,result FROM runs WHERE status IN ('running','queued')"
        )
        for row in await cursor.fetchall():
            result = json.loads(row["result"]) if row["result"] else {}
            for stream in ("stdout", "stderr"):
                try:
                    path = output_path(self.logs_dir, row["id"], stream)
                    if path.exists():
                        size = path.stat().st_size
                        with path.open("rb") as file:
                            file.seek(max(0, size - self.output_limit))
                            result[stream] = file.read(self.output_limit).decode(errors="replace")
                        result[f"{stream}_offset"] = max(0, size - self.output_limit)
                        result[f"{stream}_bytes"] = max(size, result.get(f"{stream}_bytes", 0))
                        result["truncated"] = (
                            result.get("truncated", False) or size > self.output_limit
                        )
                except ValueError:
                    pass  # Legacy IDs do not necessarily have spool files.
            result.update(
                id=row["id"],
                status="cancelled",
                duration_ms=result.get("duration_ms", 0),
                interruption="服务重启，执行已中断，已保存输出仍可读取",
            )
            await self.db.execute(
                "UPDATE runs SET status='cancelled',result=? WHERE id=?",
                (json.dumps(result, ensure_ascii=False), row["id"]),
            )
        await self.db.commit()
        self.finished_since_prune = 0

    async def close(self):
        await self.db.close()

    async def start(
        self,
        id: str,
        name: str,
        kind: str,
        source: str,
        arguments: dict,
        parent_id: str | None,
        task: str = "default",
        revision: str = "",
        trace: dict | None = None,
        status: str = "running",
    ):
        await self.db.execute(
            "INSERT INTO runs (id,name,kind,source,status,started_at,arguments,"
            "parent_id,task,revision,trace,result) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                id,
                name,
                kind,
                source,
                status,
                utcnow(),
                json.dumps(arguments),
                parent_id,
                task,
                revision,
                json.dumps(trace or {}),
                json.dumps(
                    {"id": id, "status": status, "stdout": "", "stderr": "", "duration_ms": 0}
                ),
            ),
        )
        await self.db.commit()

    async def progress(self, id: str, result: dict):
        await self.db.execute(
            "UPDATE runs SET status=?,duration_ms=?,result=? "
            "WHERE id=? AND status IN ('queued','running')",
            (result["status"], result["duration_ms"], json.dumps(result, ensure_ascii=False), id),
        )
        await self.db.commit()

    async def finish(self, id: str, status: str, duration_ms: int, result: dict):
        await self.db.execute(
            "UPDATE runs SET status=?, duration_ms=?, result=? WHERE id=?",
            (status, duration_ms, json.dumps(result, ensure_ascii=False), id),
        )
        self.finished_since_prune += 1
        if self.finished_since_prune >= 64:
            self.finished_since_prune = 0
            cursor = await self.db.execute(
                "SELECT id FROM runs WHERE status NOT IN ('running','queued') AND id NOT IN "
                "(SELECT id FROM runs ORDER BY started_at DESC LIMIT ?)",
                (self.limit,),
            )
            expired = [row[0] for row in await cursor.fetchall()]
            await self.db.execute(
                "DELETE FROM runs WHERE status NOT IN ('running','queued') AND id NOT IN "
                "(SELECT id FROM runs ORDER BY started_at DESC LIMIT ?)",
                (self.limit,),
            )

            def remove_logs():
                for run_id in expired:
                    for stream in ("stdout", "stderr"):
                        try:
                            output_path(self.logs_dir, run_id, stream).unlink(missing_ok=True)
                        except ValueError:
                            pass

            await asyncio.to_thread(remove_logs)
        await self.db.commit()

    async def runs(self, limit=50, offset=0, task: str | None = None) -> dict:
        where, params = ("WHERE task=?", (task,)) if task else ("", ())
        cursor = await self.db.execute(
            "SELECT id,name,kind,source,task,revision,trace,status,started_at,"
            "duration_ms,parent_id FROM runs "
            f"{where} ORDER BY started_at DESC LIMIT ? OFFSET ?",
            (*params, limit, offset),
        )
        rows = [dict(row) for row in await cursor.fetchall()]
        for row in rows:
            row["trace"] = json.loads(row["trace"])
        cursor = await self.db.execute(f"SELECT COUNT(*) FROM runs {where}", params)
        return {"items": rows, "total": (await cursor.fetchone())[0]}

    async def active(self, task: str) -> int:
        cursor = await self.db.execute(
            "SELECT COUNT(*) FROM runs WHERE task=? AND status IN ('running','queued')", (task,)
        )
        return (await cursor.fetchone())[0]

    async def run(self, id: str) -> dict | None:
        cursor = await self.db.execute("SELECT * FROM runs WHERE id=?", (id,))
        row = await cursor.fetchone()
        if row is None:
            return None
        item = dict(row)
        item["arguments"] = json.loads(item["arguments"])
        item["trace"] = json.loads(item["trace"])
        item["result"] = json.loads(item["result"]) if item["result"] else None
        return item

    async def delete_run(self, id: str):
        await self.db.execute("DELETE FROM runs WHERE id=?", (id,))
        await self.db.commit()
        for stream in ("stdout", "stderr"):
            try:
                output_path(self.logs_dir, id, stream).unlink()
            except (FileNotFoundError, ValueError):
                pass

    async def stats(self) -> dict:
        cursor = await self.db.execute("""
            SELECT COUNT(*) AS total,
                COALESCE(SUM(status='success'),0) AS success,
                COALESCE(SUM(status='running'),0) AS running,
                COALESCE(SUM(status IN ('failed','timeout','cancelled')),0) AS failed,
                COALESCE(AVG(duration_ms),0) AS avg_duration_ms
            FROM runs WHERE parent_id IS NULL
        """)
        return dict(await cursor.fetchone())

    async def entities(self, kind: str) -> list[dict[str, Any]]:
        cursor = await self.db.execute(
            "SELECT body FROM entities WHERE kind=? ORDER BY id", (kind,)
        )
        return [json.loads(row[0]) for row in await cursor.fetchall()]

    async def save_entity(self, kind: str, entity: dict):
        await self.db.execute(
            "INSERT INTO entities VALUES (?,?,?) ON CONFLICT(kind,id) "
            "DO UPDATE SET body=excluded.body",
            (kind, entity["id"], json.dumps(entity, ensure_ascii=False)),
        )
        await self.db.commit()

    async def delete_entity(self, kind: str, id: str):
        await self.db.execute("DELETE FROM entities WHERE kind=? AND id=?", (kind, id))
        await self.db.commit()

    async def save_entities(self, entries: list[tuple[str, dict]]):
        """One SQL statement: a merge and its audit cannot be partially committed."""
        rows = [{"kind": kind, "id": item["id"], "body": item} for kind, item in entries]
        await self.db.execute(
            "INSERT INTO entities(kind,id,body) "
            "SELECT json_extract(value,'$.kind'), json_extract(value,'$.id'), "
            "json_extract(value,'$.body') FROM json_each(?) WHERE 1 "
            "ON CONFLICT(kind,id) DO UPDATE SET body=excluded.body",
            (json.dumps(rows, ensure_ascii=False),),
        )
        await self.db.commit()
