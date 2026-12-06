"""Durable package requests; installation is performed only by the host worker."""

import asyncio
import secrets
import time
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from server.dependencies import Dependencies, inventory, missing
from server.models import ToolSpec
from server.store import utcnow


class Update(BaseModel):
    lease: str
    state: str = Field(pattern="^(building|waiting_idle|applying|ready|failed)$")
    detail: str = Field(default="", max_length=4000)


class Toolchains:
    def __init__(self, evolution, runner, reviewer):
        self.evolution, self.runner, self.reviewer = evolution, runner, reviewer
        self.store, self.lock = evolution.store, evolution.lock

    async def request_locked(self, dependencies):
        absent = missing(dependencies)
        if not absent:
            return None
        for job in await self.store.entities("toolchain_job"):
            if job["state"] != "failed" and set(absent) <= set(job["apt"]):
                if job["state"] != "ready":
                    return job
        job = dict(
            id=uuid4().hex,
            apt=absent,
            state="queued",
            created_at=utcnow(),
            attempts=0,
            detail="等待宿主 Worker",
            lease_until=0,
        )
        await self.store.save_entity("toolchain_job", job)
        return job

    async def request(self, dependencies):
        async with self.lock:
            job = await self.request_locked(dependencies)
            return self.evolution.public(job) if job else {"state": "ready"}

    async def claim(self):
        async with self.lock:
            jobs = sorted(await self.store.entities("toolchain_job"), key=lambda j: j["created_at"])
            if any(
                j["state"] in {"building", "waiting_idle", "applying"}
                and j.get("lease_until", 0) > time.time()
                for j in jobs
            ):
                return None
            for job in jobs:
                if job["state"] in {"ready", "failed"}:
                    continue
                if not missing(Dependencies(apt=job["apt"])):
                    job.update(state="ready", detail="依赖已就绪")
                    await self.store.save_entity("toolchain_job", job)
                    await self.resume_locked()
                    continue
                if job["attempts"] >= 3:
                    job.update(state="failed", detail="安装重试耗尽；可重新提交依赖")
                    await self.store.save_entity("toolchain_job", job)
                    continue
                job.update(
                    state="building",
                    lease=secrets.token_urlsafe(24),
                    lease_until=time.time() + 1800,
                    attempts=job["attempts"] + 1,
                )
                await self.store.save_entity("toolchain_job", job)
                return job
        return None

    async def resume_locked(self):
        for proposal in await self.store.entities("proposal"):
            if proposal["state"] == "waiting_dependencies" and not missing(
                ToolSpec.model_validate(proposal["content"]).dependencies
            ):
                proposal.update(state="queued", report=None)
                await self.store.save_entity("proposal", proposal)

    async def update(self, id, body, drain=False):
        async with self.lock:
            job = await self.evolution.required("toolchain_job", id)
            if (
                job["state"] == body.state
                and body.state in {"ready", "failed"}
                and (secrets.compare_digest(job.get("lease", ""), body.lease))
            ):
                return {"idle": True, **self.evolution.public(job)}
            if (
                job["state"] in {"ready", "failed"}
                or job.get("lease_until", 0) < time.time()
                or not secrets.compare_digest(job.get("lease", ""), body.lease)
            ):
                raise HTTPException(409, "工具链租约已失效")
            if drain:
                evaluations = any(
                    p["state"] == "evaluating" and p.get("lease_until", 0) > time.time()
                    for p in await self.store.entities("proposal")
                )
                if self.runner.pending or self.reviewer.workers or evaluations:
                    return {"idle": False}
                self.runner.upgrade_until = time.monotonic() + 180
                self.evolution.upgrade_until = self.runner.upgrade_until
            if body.state == "ready" and missing(Dependencies(apt=job["apt"])):
                raise HTTPException(409, "当前运行环境尚未包含所需依赖")
            job.update(
                state=body.state,
                detail=body.detail,
                updated_at=utcnow(),
                lease_until=time.time() + 1800,
            )
            await self.store.save_entity("toolchain_job", job)
            if body.state in {"ready", "failed"}:
                self.runner.upgrade_until = self.evolution.upgrade_until = 0
            if body.state == "ready":
                await self.resume_locked()
            return {"idle": True, **self.evolution.public(job)}


def router(service):
    api = APIRouter(prefix="/api")

    @api.get("/toolchains")
    async def status(q: str = ""):
        return {
            **await asyncio.to_thread(inventory, q[:200], 100),
            "worker_configured": bool(service.evolution.settings.worker_token),
            "jobs": [
                service.evolution.public(j)
                for j in (await service.store.entities("toolchain_job"))[-50:]
            ][::-1],
        }

    @api.post("/toolchains")
    async def request(body: Dependencies):
        return await service.request(body)

    @api.post("/evolution/worker/toolchains/claim")
    async def claim():
        return await service.claim()

    @api.post("/evolution/worker/toolchains/{id}")
    async def update(id: str, body: Update):
        return await service.update(id, body)

    @api.post("/evolution/worker/toolchains/{id}/drain")
    async def drain(id: str, body: Update):
        return await service.update(id, body, drain=True)

    return api
