import re
from datetime import UTC, datetime
from uuid import uuid4

from server.knowledge import Document
from server.registry import digest
from server.store import utcnow


class Experiences:
    def __init__(self, store, evolution):
        self.store, self.evolution = store, evolution

    async def open(self):
        await self.store.db.executescript("""
            CREATE VIRTUAL TABLE IF NOT EXISTS experience_fts USING fts5(id UNINDEXED, text);
        """)
        await self.store.db.execute("DELETE FROM experience_fts")
        for item in await self.store.entities("experience"):
            await self.index(item)
        await self.store.db.commit()

    async def save(self, body, id=None):
        async with self.evolution.lock:
            if id:
                await self.evolution.required("experience", id)
            if body.expires_at:
                date = datetime.fromisoformat(body.expires_at)
                if date.tzinfo is None:
                    raise ValueError("过期时间需要时区")
            item = dict(
                body.model_dump(),
                id=id or uuid4().hex,
                status="pending",
                updated_at=utcnow(),
                content_revision=uuid4().hex,
                review={"state": "queued", "attempts": 0, "next_at": 0},
            )
            entries = [("experience", item)]
            if id:
                entries.append(
                    (
                        "experience_review",
                        {
                            "id": uuid4().hex,
                            "experience_id": id,
                            "outcome": "edited",
                            "created_at": utcnow(),
                            "before": await self.evolution.required("experience", id),
                        },
                    )
                )
            await self.store.save_entities(entries)
            await self.index(item)
            return item

    async def index(self, item):
        await self.store.db.execute("DELETE FROM experience_fts WHERE id=?", (item["id"],))
        text = " ".join([item["title"], item["problem"], item["solution"], *item["tags"]])
        await self.store.db.execute("INSERT INTO experience_fts VALUES (?,?)", (item["id"], text))
        await self.store.db.commit()

    async def decide(self, id, status, note):
        async with self.evolution.lock:
            item = await self.evolution.required("experience", id)
            if status not in {"verified", "invalid", "pending"}:
                raise ValueError("经验状态无效")
            if status == "verified" and not item["evidence"]:
                raise ValueError("验证经验需要关联执行记录或来源证据")
            item.update(
                status=status,
                review_note=note,
                verified_at=utcnow(),
                content_revision=uuid4().hex,
                review={
                    "state": "queued" if status == "pending" else "manual",
                    "note": note,
                    "attempts": 0,
                },
            )
            await self.store.save_entity("experience", item)
            return item

    async def delete(self, id):
        async with self.evolution.lock:
            await self.store.delete_entity("experience", id)
            for audit in await self.store.entities("experience_review"):
                if audit.get("experience_id") == id:
                    await self.store.delete_entity("experience_review", audit["id"])
            await self.store.db.execute("DELETE FROM experience_fts WHERE id=?", (id,))
            await self.store.db.commit()

    async def search(self, query: str, limit: int = 5, config=None):
        if not query.strip() or len(query) > 4000 or not 1 <= limit <= 50:
            raise ValueError("检索参数无效")
        # Token search plus Unicode substring fallback for Chinese phrases.
        tokens = re.findall(r"\w+", query)[:20]
        expression = " OR ".join('"' + t.replace('"', '""') + '"' for t in tokens)
        ranked = []
        if expression:
            cursor = await self.store.db.execute(
                "SELECT id FROM experience_fts WHERE experience_fts MATCH ? "
                "ORDER BY rank LIMIT 100",
                (expression,),
            )
            ranked = [row[0] for row in await cursor.fetchall()]
        candidates = await self.store.entities("experience")
        ordered = sorted(
            candidates, key=lambda r: ranked.index(r["id"]) if r["id"] in ranked else 101
        )
        docs = []
        for item in ordered:
            text = "\n".join([item["title"], item["problem"], item["solution"]])
            expired = item.get("expires_at") and datetime.fromisoformat(
                item["expires_at"]
            ) <= datetime.now(UTC)
            if item["status"] != "verified" or expired:
                continue
            if config and config.get("scope") and item["scope"] != config["scope"]:
                continue
            if item["id"] not in ranked and query.casefold() not in text.casefold():
                continue
            docs.append(
                Document(
                    id=item["id"],
                    text=text,
                    metadata={
                        # Raw evidence can contain case-specific responses and answers.
                        # Keep it in the record/history, not in recalled task context.
                        "evidence": [
                            "run:" + ref.removeprefix("run:")
                            for ref in item["evidence"]
                            if re.fullmatch(r"(?:run:)?[0-9a-f]{32}", ref)
                        ],
                        "evidence_count": len(item["evidence"]),
                        "review_id": item.get("review", {}).get("audit_id"),
                        "scope": item["scope"],
                        "revision": item.get("revision"),
                        "verified_at": item.get("verified_at"),
                    },
                )
            )
            if len(docs) == limit:
                break
        return docs


class Events:
    def __init__(self, store, settings, evolution):
        self.store, self.settings, self.evolution = store, settings, evolution

    def redact(self, text):
        for value in [
            self.settings.mcp_token,
            self.settings.admin_token,
            self.settings.worker_token,
        ]:
            if value:
                text = text.replace(value, "[redacted]")
        return re.sub(
            r"(?i)(bearer\s+|(?:password|token|secret|api[_-]?key)\s*[=:]\s*)[^\s,;]+",
            r"\1[redacted]",
            text,
        )

    async def record(self, body):
        async with self.evolution.lock:
            if await self.evolution.get("event", body.id):
                return {"ok": True, "duplicate": True}
            item = dict(body.model_dump(), summary=self.redact(body.summary), created_at=utcnow())
            await self.store.save_entity("event", item)
            if body.event == "PostToolUseFailure":
                tool = body.tool.split("__")[-1]
                issue_id = digest(
                    {"tool": tool, "session": body.session_id, "summary": item["summary"]}
                )
                if not await self.evolution.get("issue", issue_id):
                    await self.store.save_entity(
                        "issue",
                        {
                            "id": issue_id,
                            "tool": tool,
                            "summary": item["summary"],
                            "event_id": body.id,
                            "state": "pending",
                            "created_at": utcnow(),
                        },
                    )
            # Bound telemetry independently from execution history.
            await self.store.db.execute(
                "DELETE FROM entities WHERE kind='event' AND rowid NOT IN "
                "(SELECT rowid FROM entities WHERE kind='event' ORDER BY rowid DESC LIMIT 2000)"
            )
            await self.store.db.commit()
            return {"ok": True}
