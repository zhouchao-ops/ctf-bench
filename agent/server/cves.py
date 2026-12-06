"""User-maintained CVE records. No bundled data or external fetching."""

import json
import re
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import ConfigDict, Field, HttpUrl, field_validator

from server.evolution_models import StrictModel
from server.store import utcnow

Severity = Literal["unknown", "low", "medium", "high", "critical"]
ShortText = Annotated[str, Field(min_length=1, max_length=200)]


def normalize_id(value: str) -> str:
    value = value.strip().upper()
    if re.fullmatch(r"CVE-\d{4}-\d{4,19}", value):
        return value
    if re.fullmatch(r"(?:VULN|QIMING)-[0-9A-Z-]{6,40}", value):
        return value
    raise ValueError(
        "编号格式应为 CVE-年份-至少四位数字，或 VULN-... / QIMING-..."
    )


class CveInput(StrictModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    cve_id: str = Field(max_length=28)
    title: str = Field(min_length=1, max_length=240)
    description: str = Field(default="", max_length=20000)
    products: list[ShortText] = Field(default_factory=list, max_length=30)
    affected_versions: str = Field(default="", max_length=4000)
    severity: Severity = "unknown"
    cvss_score: float | None = Field(default=None, ge=0, le=10)
    published_date: date | None = None
    remediation: str = Field(default="", max_length=10000)
    references: list[HttpUrl] = Field(default_factory=list, max_length=50)
    tags: list[ShortText] = Field(default_factory=list, max_length=30)
    source: Literal["reference", "manual", "agent"] = "manual"
    status: Literal["discovered", "exploited", "verified"] = "discovered"
    task_id: str = Field(default="", max_length=64)
    evidence: str = Field(default="", max_length=20000)

    @field_validator("cve_id")
    @classmethod
    def valid_id(cls, value):
        return normalize_id(value)


class CveSearch(StrictModel):
    query: str = Field(default="", max_length=300)
    product: str = Field(default="", max_length=200)
    severity: Severity | None = None
    limit: int = Field(default=20, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=1_000_000)


class CveImport(StrictModel):
    records: list[CveInput] = Field(min_length=1, max_length=500)
    mode: Literal["skip", "replace"] = "skip"


def contains(value):
    return "%" + value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


class CveLibrary:
    def __init__(self, store, lock):
        self.store, self.lock = store, lock

    async def get(self, cve_id):
        cve_id = normalize_id(cve_id)
        cursor = await self.store.db.execute(
            "SELECT body FROM entities WHERE kind='cve' AND id=?", (cve_id,)
        )
        row = await cursor.fetchone()
        if not row:
            raise HTTPException(404, "CVE 记录不存在")
        return json.loads(row[0])

    async def search(self, filters: CveSearch):
        where, params = ["kind='cve'"], []
        searchable = (
            "id || ' ' || json_extract(body,'$.title') || ' ' || "
            "json_extract(body,'$.description') || ' ' || "
            "json_extract(body,'$.products') || ' ' || "
            "json_extract(body,'$.affected_versions') || ' ' || json_extract(body,'$.tags')"
        )
        for term in filters.query.split():
            where.append(f"({searchable}) LIKE ? ESCAPE '\\'")
            params.append(contains(term))
        if filters.product.strip():
            where.append(
                "EXISTS (SELECT 1 FROM json_each(entities.body,'$.products') "
                "WHERE value LIKE ? ESCAPE '\\')"
            )
            params.append(contains(filters.product.strip()))
        if filters.severity:
            where.append("json_extract(body,'$.severity')=?")
            params.append(filters.severity)
        clause = " AND ".join(where)
        cursor = await self.store.db.execute(
            f"SELECT COUNT(*) FROM entities WHERE {clause}", params
        )
        total = (await cursor.fetchone())[0]
        cursor = await self.store.db.execute(
            f"SELECT body FROM entities WHERE {clause} "
            "ORDER BY (id=?) DESC, json_extract(body,'$.updated_at') DESC, id DESC "
            "LIMIT ? OFFSET ?",
            [*params, filters.query.strip().upper(), filters.limit, filters.offset],
        )
        items = []
        for row in await cursor.fetchall():
            record = json.loads(row[0])
            items.append(
                {
                    **{
                        key: record[key]
                        for key in (
                            "cve_id",
                            "title",
                            "products",
                            "affected_versions",
                            "severity",
                            "cvss_score",
                            "published_date",
                            "tags",
                            "updated_at",
                        )
                    },
                    "source": record.get("source", "manual"),
                    "status": record.get("status", "discovered"),
                    "task_id": record.get("task_id", ""),
                    "summary": record["description"][:600],
                }
            )
        return {"items": items, "total": total, "limit": filters.limit, "offset": filters.offset}

    async def save(self, body: CveInput, *, create=False):
        async with self.lock:
            cursor = await self.store.db.execute(
                "SELECT body FROM entities WHERE kind='cve' AND id=?", (body.cve_id,)
            )
            row = await cursor.fetchone()
            if create and row:
                raise HTTPException(409, "CVE 编号已存在")
            if not create and not row:
                raise HTTPException(404, "CVE 记录不存在")
            record = {
                **body.model_dump(mode="json"),
                "id": body.cve_id,
                "created_at": json.loads(row[0])["created_at"] if row else utcnow(),
                "updated_at": utcnow(),
            }
            await self.store.save_entity("cve", record)
            return record

    async def report(self, body: CveInput):
        """Record a confirmed finding from an agent or the console."""
        return await self.save(body, create=True)

    async def delete(self, cve_id):
        async with self.lock:
            record = await self.get(cve_id)
            await self.store.delete_entity("cve", record["id"])

    async def import_records(self, body: CveImport):
        ids = [record.cve_id for record in body.records]
        if len(set(ids)) != len(ids):
            raise ValueError("导入文件内存在重复 CVE 编号")
        async with self.lock:
            cursor = await self.store.db.execute(
                "SELECT body FROM entities WHERE kind='cve' AND id IN "
                "(SELECT value FROM json_each(?))",
                (json.dumps(ids),),
            )
            existing = {
                record["id"]: record
                for record in (json.loads(row[0]) for row in await cursor.fetchall())
            }
            entries, skipped, updated = [], 0, 0
            for record in body.records:
                previous = existing.get(record.cve_id)
                if previous and body.mode == "skip":
                    skipped += 1
                    continue
                updated += int(previous is not None)
                entries.append(
                    (
                        "cve",
                        {
                            **record.model_dump(mode="json"),
                            "id": record.cve_id,
                            "created_at": previous["created_at"] if previous else utcnow(),
                            "updated_at": utcnow(),
                        },
                    )
                )
            if entries:
                await self.store.save_entities(entries)
            return {"created": len(entries) - updated, "updated": updated, "skipped": skipped}


def router(library):
    api = APIRouter(prefix="/api/cves")

    @api.get("")
    async def search(filters: Annotated[CveSearch, Query()]):
        return await library.search(filters)

    @api.post("", status_code=201)
    async def create(body: CveInput):
        return await library.save(body, create=True)

    @api.post("/import")
    async def import_records(body: CveImport):
        return await library.import_records(body)

    @api.get("/{cve_id}")
    async def get(cve_id: str):
        return await library.get(cve_id)

    @api.put("/{cve_id}")
    async def update(cve_id: str, body: CveInput):
        if normalize_id(cve_id) != body.cve_id:
            raise ValueError("编辑时不能修改 CVE 编号")
        return await library.save(body)

    @api.delete("/{cve_id}")
    async def delete(cve_id: str):
        await library.delete(cve_id)
        return {"deleted": normalize_id(cve_id)}

    return api
