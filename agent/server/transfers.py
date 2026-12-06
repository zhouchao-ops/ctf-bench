"""Versioned, module-scoped JSON transfers for administrator-managed data."""

import json
from datetime import datetime
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response
from pydantic import Field, model_validator

from server.cves import CveInput
from server.dependencies import Dependencies
from server.evolution_models import Experience, StrictModel, Suite
from server.models import ToolFile, Toolset, ToolSpec
from server.registry import digest
from server.store import utcnow

Module = Literal["tools", "toolsets", "experiences", "cves", "suites"]
MODELS = {
    "tools": ToolSpec,
    "toolsets": Toolset,
    "experiences": Experience,
    "cves": CveInput,
    "suites": Suite,
}
KINDS = {"toolsets": "toolsets", "experiences": "experience", "cves": "cve", "suites": "suite"}
LABELS = {
    "tools": "工具",
    "toolsets": "工具集",
    "experiences": "经验",
    "cves": "CVE",
    "suites": "评测集",
}
MAX_BYTES = 20 * 1024 * 1024


class ExperienceRecord(Experience):
    id: str = Field(pattern=r"^[0-9a-f]{32}$")

    @model_validator(mode="after")
    def valid_expiry(self):
        if self.expires_at and datetime.fromisoformat(self.expires_at).tzinfo is None:
            raise ValueError("过期时间需要时区")
        return self


class Bundle(StrictModel):
    format: Literal["kali-toolbox"] = "kali-toolbox"
    version: Literal[1] = 1
    module: Module
    exported_at: str | None = None
    records: list[dict] = Field(max_length=50000)


class ImportRequest(StrictModel):
    bundle: Bundle
    mode: Literal["skip", "replace"] = "skip"
    expected_state: str | None = None


def key(module, record):
    return record[{"tools": "name", "cves": "cve_id", "suites": "target"}.get(module, "id")]


class Transfers:
    def __init__(self, registry, store, lock, experiences, bridge, toolchains):
        self.registry, self.store, self.lock = registry, store, lock
        self.experiences, self.bridge, self.toolchains = experiences, bridge, toolchains

    async def current(self, module):
        if module == "tools":
            return [s.model_dump(mode="json") for s in self.registry.tools.values()]
        return await self.store.entities(KINDS[module])

    async def export(self, module):
        async with self.lock:
            records = []
            for item in await self.current(module):
                # Merged sources are retained in audit history, not portable active records.
                if module == "experiences" and item.get("status") == "merged":
                    continue
                model = ExperienceRecord if module == "experiences" else MODELS[module]
                records.append({k: v for k, v in item.items() if k in model.model_fields})
            records.sort(key=lambda item: key(module, item))
            return Bundle(module=module, exported_at=utcnow(), records=records)

    def validate_records(self, bundle):
        model = ExperienceRecord if bundle.module == "experiences" else MODELS[bundle.module]
        records = []
        for index, raw in enumerate(bundle.records):
            try:
                value = model.model_validate(raw).model_dump(mode="json")
                if bundle.module == "tools" and (
                    value["name"] == "knowledge_search"
                    or value["name"].startswith(("evolution_", "experience_", "toolbox_", "cve_"))
                ):
                    raise ValueError("工具名称为保留名称")
                records.append(value)
            except ValueError as exc:
                raise ValueError(f"第 {index + 1} 条记录无效：{exc}") from exc
        ids = [key(bundle.module, record) for record in records]
        if len(ids) != len(set(ids)):
            raise ValueError("文件内存在重复标识")
        return records

    async def plan_locked(self, body):
        module = body.bundle.module
        incoming = self.validate_records(body.bundle)
        current = await self.current(module)
        existing = {key(module, item): item for item in current}
        selected = [r for r in incoming if body.mode == "replace" or key(module, r) not in existing]
        if module == "tools":
            combined = {**existing, **{r["name"]: r for r in selected}}
            ToolFile.model_validate({"tools": list(combined.values())})
        if module == "toolsets":
            missing = sorted(
                {name for r in selected for name in r["tools"] if name not in self.registry.tools}
            )
            if missing:
                raise ValueError("请先导入工具：" + ", ".join(missing))
        changed = sum(key(module, r) in existing for r in selected)
        state = digest(
            {
                "module": module,
                "mode": body.mode,
                "incoming": incoming,
                "current": sorted(current, key=lambda r: key(module, r)),
            }
        )
        result = {
            "module": module,
            "total": len(incoming),
            "created": len(selected) - changed,
            "updated": changed,
            "skipped": len(incoming) - len(selected),
            "state": state,
        }
        return result, selected, existing

    async def preview(self, body):
        async with self.lock:
            result, _, _ = await self.plan_locked(body)
            return result

    async def apply(self, body):
        async with self.lock:
            result, selected, existing = await self.plan_locked(body)
            if not body.expected_state or body.expected_state != result["state"]:
                raise HTTPException(409, "数据或导入选项已变化，请重新预览")
            module = body.bundle.module
            if not selected:
                return result
            if module == "tools":
                combined = {**existing, **{r["name"]: r for r in selected}}
                self.registry.replace([ToolSpec.model_validate(r) for r in combined.values()])
                for record in selected:
                    await self.toolchains.request_locked(
                        Dependencies.model_validate(record.get("dependencies", {}))
                    )
                await self.bridge.refresh()
            else:
                entries = []
                for record in selected:
                    id = key(module, record)
                    item = {**record, "id": id}
                    if module == "experiences":
                        item.update(
                            status="pending",
                            updated_at=utcnow(),
                            content_revision=uuid4().hex,
                            review={"state": "queued", "attempts": 0, "next_at": 0},
                        )
                        if id in existing:
                            entries.append(
                                (
                                    "experience_review",
                                    {
                                        "id": uuid4().hex,
                                        "experience_id": id,
                                        "outcome": "edited",
                                        "created_at": utcnow(),
                                        "before": existing[id],
                                        "source": "import",
                                    },
                                )
                            )
                    elif module == "cves":
                        item.update(
                            created_at=existing.get(id, {}).get("created_at", utcnow()),
                            updated_at=utcnow(),
                        )
                    elif module == "suites":
                        item["revision"] = digest(record)
                    entries.append((KINDS[module], item))
                await self.store.save_entities(entries)
                if module == "experiences":
                    for kind, item in entries:
                        if kind == "experience":
                            await self.experiences.index(item)
            return result


async def read_import(request):
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BYTES:
            raise HTTPException(413, "导入内容不能超过 20 MB")
        chunks.append(chunk)
    try:
        return ImportRequest.model_validate_json(b"".join(chunks))
    except ValueError as exc:
        raise ValueError(f"导入文件格式无效：{exc}") from exc


def router(transfers):
    api = APIRouter(prefix="/api/transfers")

    @api.get("/modules")
    async def modules():
        return [{"id": id, "label": label} for id, label in LABELS.items()]

    @api.get("/{module}/export")
    async def export(module: Module):
        bundle = await transfers.export(module)
        data = json.dumps(bundle.model_dump(mode="json"), ensure_ascii=False, indent=2)
        if len(data.encode()) > MAX_BYTES - 1024:
            raise HTTPException(413, "导出内容超过单文件上限，请使用数据库备份")
        return Response(
            data,
            media_type="application/json",
            headers={
                "Content-Disposition": f'attachment; filename="toolbox-{module}.json"',
            },
        )

    @api.post("/preview")
    async def preview(request: Request):
        return await transfers.preview(await read_import(request))

    @api.post("/import")
    async def apply(request: Request):
        return await transfers.apply(await read_import(request))

    return api
