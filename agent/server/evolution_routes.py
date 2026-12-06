from fastapi import APIRouter, HTTPException, Query

from server.evolution_models import (
    Decision,
    Event,
    Experience,
    Proposal,
    Rollback,
    Suite,
    WorkerReport,
)


def router(evolution, experiences, events):
    api = APIRouter(prefix="/api")

    @api.get("/evolution/proposals")
    async def proposals():
        items = sorted(
            await evolution.store.entities("proposal"), key=lambda p: p["created_at"], reverse=True
        )
        return [evolution.public(p) for p in items]

    @api.post("/evolution/proposals", status_code=201)
    @api.post("/evolution/agent/proposals", status_code=201)
    async def propose(body: Proposal):
        return await evolution.propose(body)

    @api.put("/evolution/proposals/{id}")
    async def edit_proposal(id: str, body: Proposal):
        return await evolution.propose(body, id)

    @api.post("/evolution/proposals/{id}/evaluate")
    @api.post("/evolution/agent/proposals/{id}/evaluate")
    async def evaluate(id: str):
        return evolution.public(await evolution.evaluate(id))

    @api.post("/evolution/proposals/{id}/publish")
    async def publish(id: str, body: Decision):
        return await evolution.publish(id, body.note)

    @api.post("/evolution/proposals/{id}/reject")
    async def reject(id: str, body: Decision):
        async with evolution.lock:
            item = await evolution.required("proposal", id)
            if item["state"] in {"published", "rolled_back"}:
                raise HTTPException(409, "已发布候选请使用回滚")
            item.update(state="rejected", review_note=body.note)
            await evolution.store.save_entity("proposal", item)
            return evolution.public(item)

    @api.get("/evolution/suites")
    async def suites():
        return await evolution.store.entities("suite")

    @api.put("/evolution/suites/{target}")
    async def save_suite(target: str, body: Suite):
        if target != body.target:
            raise ValueError("目标不匹配")
        return await evolution.save_suite(body)

    @api.get("/evolution/releases")
    async def releases():
        return sorted(await evolution.store.entities("release"), key=lambda r: r["created_at"])

    @api.post("/evolution/releases/{id}/rollback")
    async def rollback(id: str, body: Decision):
        return await evolution.rollback_release(id, body.note)

    @api.get("/tools/{name}/versions")
    async def versions(name: str):
        return {
            "current": evolution.registry.revision(name),
            "items": evolution.registry.history(name),
        }

    @api.post("/tools/{name}/rollback")
    async def rollback_tool(name: str, body: Rollback):
        async with evolution.lock:
            if evolution.registry.revision(name) != body.expected_revision:
                raise HTTPException(409, "正式版本已变化，请刷新后重试")
            version = next(
                (v for v in evolution.registry.history(name) if v["revision"] == body.revision),
                None,
            )
            if version is None:
                raise HTTPException(404, "版本不存在")
            before = await evolution.current("tool", name)
            await evolution.activate("tool", name, version["spec"])
            from uuid import uuid4

            from server.store import utcnow

            await evolution.store.save_entity(
                "audit",
                {
                    "id": uuid4().hex,
                    "action": "rollback",
                    "target": name,
                    "before": before,
                    "after": version["spec"],
                    "note": body.note,
                    "created_at": utcnow(),
                },
            )
            return {"revision": body.revision}

    @api.post("/evolution/worker/claim")
    async def claim():
        return await evolution.claim()

    @api.post("/evolution/worker/{id}/complete")
    async def complete(id: str, body: WorkerReport):
        return await evolution.complete(id, body)

    @api.get("/evolution/issues")
    @api.get("/evolution/agent/issues")
    async def issues():
        return await evolution.store.entities("issue")

    @api.post("/evolution/agent/issues/claim")
    async def claim_issue():
        import time

        async with evolution.lock:
            for item in await evolution.store.entities("issue"):
                if item["state"] == "pending":
                    item.update(state="analyzing", started_at=time.time())
                    await evolution.store.save_entity("issue", item)
                    return item
        return None

    @api.post("/evolution/agent/issues/{id}/complete")
    async def complete_issue(id: str, body: Decision):
        async with evolution.lock:
            item = await evolution.required("issue", id)
            item.update(state="analyzed", result=events.redact(body.note))
            await evolution.store.save_entity("issue", item)
            return item

    @api.post("/evolution/issues/{id}/retry")
    async def retry_issue(id: str):
        async with evolution.lock:
            item = await evolution.required("issue", id)
            item["state"] = "pending"
            await evolution.store.save_entity("issue", item)
            return item

    @api.get("/evolution/context/{target}")
    @api.get("/evolution/agent/context/{target}")
    async def context(target: str):
        return await evolution.context(target)

    @api.get("/evolution/artifacts")
    @api.get("/evolution/agent/artifacts")
    async def artifacts():
        return await evolution.store.entities("artifact")

    @api.get("/experiences")
    async def experience_list():
        return await evolution.store.entities("experience")

    @api.post("/experiences", status_code=201)
    @api.post("/evolution/agent/experiences", status_code=201)
    async def add_experience(body: Experience):
        return await experiences.save(body)

    @api.put("/experiences/{id}")
    async def edit_experience(id: str, body: Experience):
        return await experiences.save(body, id)

    @api.post("/experiences/{id}/{status}")
    async def experience_decision(id: str, status: str, body: Decision):
        return await experiences.decide(id, status, body.note)

    @api.delete("/experiences/{id}")
    async def delete_experience(id: str):
        await experiences.delete(id)
        return {"ok": True}

    @api.get("/experiences/search")
    @api.get("/evolution/agent/experiences/search")
    async def search_experience(q: str = Query(min_length=1, max_length=4000)):
        return await experiences.search(q)

    @api.post("/events")
    async def record_event(body: Event):
        return await events.record(body)

    @api.get("/events")
    async def event_list():
        return (await evolution.store.entities("event"))[-100:]

    return api
