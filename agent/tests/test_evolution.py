"""Temporary DB + local benign subprocesses only. Never connects to Docker/live service."""

import asyncio
import sys
import time

import httpx
import pytest
from fastmcp import Client

from server.app import create_app
from server.evaluation_worker import DockerSandbox, evaluate_job
from server.evolution_models import Observation, WorkerReport
from server.models import CallContext
from server.registry import Registry
from server.tasks import context_task

pytestmark = pytest.mark.anyio


def tool(code="print('broken')"):
    return {
        "name": "repair_demo",
        "title": "Repair demo",
        "description": "test",
        "command": sys.executable,
        "args": ["-c", code, "{{text}}"],
        "input_schema": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        },
        "timeout": 5,
    }


async def proposal(client, code="import sys; print(sys.argv[1].upper())"):
    response = await client.post(
        "/api/evolution/proposals",
        json={
            "target": "repair_demo",
            "title": "Uppercase repair",
            "reason": "Observed incorrect output",
            "content": tool(code),
            "evidence": ["test-case"],
        },
    )
    assert response.status_code == 201, response.text
    return response.json()


async def suite(client):
    response = await client.put(
        "/api/evolution/suites/repair_demo",
        json={
            "target": "repair_demo",
            "cases": [
                {"id": "normal", "arguments": {"text": "Hello"}, "stdout_equals": "HELLO\n"},
                {"id": "unicode", "arguments": {"text": "中文"}, "stdout_equals": "中文\n"},
            ],
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


class LocalTestSandbox:
    """Trusted test constants only; production always uses DockerSandbox."""

    image = "local-test-only"

    async def run(self, spec, arguments, timeout):
        start = time.monotonic()
        process = await asyncio.create_subprocess_exec(
            *Registry.argv(spec, Registry.arguments(spec, arguments)),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        async with asyncio.timeout(timeout):
            out, err = await process.communicate()
        return Observation(
            status="success",
            stdout=out.decode(),
            stderr=err.decode(),
            exit_code=process.returncode,
            duration_ms=int((time.monotonic() - start) * 1000),
        )


async def finish(app, item):
    evolution = app.state.evolution
    await evolution.evaluate(item["id"])
    job = await evolution.claim()
    assert job["id"] == item["id"]
    report = await evaluate_job(job, LocalTestSandbox())
    return await evolution.complete(item["id"], WorkerReport.model_validate(report))


async def test_repair_release_task_pin_and_rollback(service):
    client, app = service
    await client.post("/api/tools", json=tool())
    invocation = {"arguments": {"text": "Hello"}, "context": {"session_id": "s", "agent_id": "a"}}
    before = (await client.post("/api/tools/repair_demo/run", json=invocation)).json()
    assert before["stdout"] == "broken\n"
    await suite(client)
    item = await proposal(client)
    assert (
        await client.post(f"/api/evolution/proposals/{item['id']}/publish", json={"note": "skip"})
    ).status_code == 409
    evaluated = await finish(app, item)
    assert evaluated["state"] == "passed" and evaluated["report"]["improved"]
    assert all(not r["passed"] for r in evaluated["report"]["baseline"])
    published = (
        await client.post(
            f"/api/evolution/proposals/{item['id']}/publish", json={"note": "reviewed"}
        )
    ).json()
    assert published["state"] == "published"
    pinned = (await client.post("/api/tools/repair_demo/run", json=invocation)).json()
    assert pinned["stdout"] == "broken\n"
    invocation["context"]["agent_id"] = "b"
    current = (await client.post("/api/tools/repair_demo/run", json=invocation)).json()
    assert current["stdout"] == "HELLO\n"
    detail = (await client.get(f"/api/runs/{current['id']}")).json()
    assert detail["trace"]["agent_id"] == "b" and len(detail["revision"]) == 64
    assert (
        await client.post(
            f"/api/evolution/releases/{published['release_id']}/rollback", json={"note": "revert"}
        )
    ).status_code == 200
    latest = (
        await client.post("/api/tools/repair_demo/run", json={"arguments": {"text": "Hello"}})
    ).json()
    assert latest["stdout"] == "broken\n"
    assert (await client.post("/api/tools/repair_demo/run", json=invocation)).json()[
        "stdout"
    ] == "HELLO\n"
    assert len((await client.get("/api/tools/repair_demo/versions")).json()["items"]) == 2


async def test_output_assertions_stale_suite_and_stale_base(service):
    client, app = service
    await client.post("/api/tools", json=tool())
    original_suite = await suite(client)
    bad = await proposal(client, "print('wrong')")
    assert (await finish(app, bad))["state"] == "failed"  # exit 0 is insufficient
    good = await proposal(client)
    await finish(app, good)
    original_suite["cases"][0]["stdout_equals"] = "different\n"
    await client.put(
        "/api/evolution/suites/repair_demo",
        json={k: original_suite[k] for k in ("target", "cases")},
    )
    assert (
        await client.post(
            f"/api/evolution/proposals/{good['id']}/publish", json={"note": "reviewed"}
        )
    ).status_code == 409
    await suite(client)
    await client.put("/api/tools/repair_demo", json=tool("print('changed')"))
    assert (
        await client.post(
            f"/api/evolution/proposals/{good['id']}/publish", json={"note": "reviewed"}
        )
    ).status_code == 409


async def test_frozen_candidate_expired_worker_and_budget(service):
    client, app = service
    await suite(client)
    item = await proposal(client)
    engine = app.state.evolution
    await engine.evaluate(item["id"])
    first = await engine.claim()
    body = {k: item[k] for k in ("kind", "target", "title", "reason", "content", "evidence")}
    assert (
        await client.put(f"/api/evolution/proposals/{item['id']}", json=body)
    ).status_code == 409
    assert await engine.claim() is None
    for _ in range(3):
        current = await engine.required("proposal", item["id"])
        current["lease_until"] = 0
        await engine.store.save_entity("proposal", current)
        await engine.claim()
    assert (await engine.required("proposal", item["id"]))["state"] == "failed"
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        await engine.complete(
            item["id"],
            WorkerReport(lease=first["lease"], baseline=[], candidate=[], environment="test"),
        )
    assert (await client.post(f"/api/evolution/proposals/{item['id']}/evaluate")).status_code == 409


async def test_separate_agent_admin_worker_permissions(settings):
    settings.admin_token = "admin-unique-credential-123456789"
    settings.worker_token = "worker-unique-credential-123456789"
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            agent = {"Authorization": f"Bearer {settings.mcp_token}"}
            admin = {"Authorization": f"Bearer {settings.admin_token}"}
            worker = {"Authorization": f"Bearer {settings.worker_token}"}
            for path in (
                "/api/tools",
                "/api/evolution/suites",
                "/api/experiences",
                "/api/overview",
            ):
                assert (await client.get(path, headers=agent)).status_code == 401
                assert (await client.get(path, headers=admin)).status_code == 200
                assert (await client.get(path, headers=worker)).status_code == 401
            assert (
                await client.post("/api/evolution/worker/claim", headers=agent)
            ).status_code == 401
            assert (
                await client.post("/api/evolution/worker/claim", headers=admin)
            ).status_code == 401
            assert (
                await client.post("/api/evolution/worker/claim", headers=worker)
            ).status_code == 200
            assert (
                await client.get("/api/evolution/agent/issues", headers=agent)
            ).status_code == 200
            assert (
                await client.post(
                    "/api/evolution/proposals/x/publish", headers=agent, json={"note": "x"}
                )
            ).status_code == 401


async def test_experience_verification_expiry_adapter_and_events(service):
    client, app = service
    body = {
        "title": "Unicode",
        "problem": "中文检索",
        "solution": "使用 Unicode",
        "evidence": ["run:abc"],
    }
    item = (await client.post("/api/experiences", json=body)).json()
    assert (await client.get("/api/experiences/search", params={"q": "中文"})).json() == []
    await client.post(f"/api/experiences/{item['id']}/verified", json={"note": "checked"})
    assert len((await client.get("/api/experiences/search", params={"q": "中文"})).json()) == 1
    source = {
        "id": "experiences",
        "name": "经验",
        "adapter": "experience",
        "config": {},
        "enabled": True,
    }
    assert (await client.post("/api/knowledge", json=source)).status_code == 201
    assert (
        len(
            (
                await client.post("/api/knowledge/experiences/search", json={"query": "Unicode"})
            ).json()
        )
        == 1
    )
    body["expires_at"] = "2000-01-01T00:00:00+00:00"
    await client.put(f"/api/experiences/{item['id']}", json=body)
    await client.post(f"/api/experiences/{item['id']}/verified", json={"note": "checked"})
    assert (await client.get("/api/experiences/search", params={"q": "Unicode"})).json() == []
    event = {
        "id": "event-one",
        "event": "PostToolUseFailure",
        "tool": "mcp__kali-toolbox__repair_demo",
        "summary": "token=verysecret",
    }
    await client.post("/api/events", json=event)
    assert (await client.post("/api/events", json=event)).json()["duplicate"]
    issues = (await client.get("/api/evolution/issues")).json()
    assert len(issues) == 1 and "verysecret" not in issues[0]["summary"]


async def test_mcp_context_and_no_publisher(service):
    client, app = service
    await client.post("/api/tools", json=tool("import os; print(os.getcwd())"))
    async with Client(app.state.bridge.server) as mcp:
        names = {t.name for t in await mcp.list_tools()}
        assert "evolution_propose" in names and "evolution_publish" not in names
        results = []
        for agent in ("a", "b"):
            result = await mcp.call_tool(
                "repair_demo", {"text": "x", "_context": {"session_id": "same", "agent_id": agent}}
            )
            results.append(result.structured_content["stdout"])
        assert results[0] != results[1]


async def test_worker_container_boundary():
    command = DockerSandbox("sha256:test").command(
        "toolbox-eval-test", ["python3", "-c", "print(1)"]
    )
    for option in (
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--pull=never",
        "--memory=256m",
    ):
        assert option in command
    assert not any(v in command for v in ("-v", "--volume", "--mount", "--privileged"))
    assert "--entrypoint" in command and "sha256:test" in command


async def test_overview_uses_real_runs(service):
    client, _ = service
    await client.post("/api/tools", json=tool())
    await client.post("/api/tools/repair_demo/run", json={"arguments": {"text": "x"}})
    data = (await client.get("/api/overview")).json()
    assert sum(row["total"] for row in data["trend"]) == 1
    assert data["recent"][0]["name"] == "repair_demo"
    assert data["resources"]["disk_total_bytes"] > 0
    assert data["tasks"] and data["evolution"]["queued"] == 0


async def test_resource_locks_and_queued_task_lease(service, monkeypatch):
    _, app = service
    runner = app.state.bridge.runner
    from server.models import ToolSpec

    locked = ToolSpec.model_validate(tool()).model_copy(
        update={"resource_locks": ["shared-resource"]}
    )
    runner.registry.replace([locked])
    entered = asyncio.Event()
    release = asyncio.Event()
    calls = []

    async def blocked(*args):
        calls.append(args)
        entered.set()
        await release.wait()

    monkeypatch.setattr(runner, "_execute", blocked)
    context_a = CallContext(session_id="s", agent_id="a")
    context_b = CallContext(session_id="s", agent_id="b")
    a = asyncio.create_task(runner.run(locked.name, {"text": "x"}, context=context_a))
    await entered.wait()
    b = asyncio.create_task(runner.run(locked.name, {"text": "x"}, context=context_b))
    await asyncio.sleep(0.02)
    assert len(calls) == 1
    task_id = context_task(context_b)
    assert runner.tasks.leases[task_id] == 1
    with pytest.raises(ValueError):
        runner.tasks.release(task_id)
    import os

    home = runner.tasks.root / task_id
    os.utime(home, (0, 0))
    assert task_id not in runner.tasks.sweep(force=True)
    release.set()
    await asyncio.gather(a, b)
    assert len(calls) == 2 and not runner.tasks.leases


async def test_task_directory_errors_fail_closed(service, monkeypatch):
    client, app = service
    await client.post("/api/tools", json=tool())

    def fail(name):
        raise ValueError("cannot create isolated directory")

    monkeypatch.setattr(app.state.bridge.runner.tasks, "home", fail)
    response = await client.post("/api/tools/repair_demo/run", json={"arguments": {"text": "x"}})
    assert response.status_code == 422
    assert (await client.get("/api/runs")).json()["total"] == 0
    assert not app.state.bridge.runner.tasks.leases


async def test_queue_backpressure_and_cancel_release(service, monkeypatch):
    client, app = service
    runner = app.state.bridge.runner
    await client.post("/api/tools", json=tool())
    runner.settings.concurrency = 1
    runner.settings.queue_limit = 0
    entered = asyncio.Event()

    async def block(*args):
        entered.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(runner, "_execute", block)
    task = asyncio.create_task(runner.run("repair_demo", {"text": "x"}))
    await entered.wait()
    response = await client.post("/api/tools/repair_demo/run", json={"arguments": {"text": "x"}})
    assert response.status_code == 429 and response.headers["Retry-After"] == "1"
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert runner.pending == 0 and not runner.tasks.leases


async def test_auto_publish_only_with_explicit_policy_and_improvement(service):
    client, app = service
    await client.post("/api/tools", json=tool())
    await suite(client)
    app.state.evolution.settings.admin_token = "separate-admin-token-1234567890"
    app.state.evolution.settings.auto_publish_tools = ["repair_demo"]
    item = await proposal(client)
    result = await finish(app, item)
    assert result["state"] == "published"
    release = await app.state.evolution.required("release", result["release_id"])
    assert release["automatic"] is True
    second = await proposal(client)
    assert (await finish(app, second))["state"] == "passed"  # No improvement: review required.


async def test_persisted_queue_and_release_recovery(settings):
    first = create_app(settings)
    async with first.router.lifespan_context(first):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=first),
            base_url="http://testserver",
            headers={"Authorization": f"Bearer {settings.mcp_token}"},
        ) as client:
            await client.post("/api/tools", json=tool())
            await suite(client)
            item = await proposal(client)
            await first.state.evolution.evaluate(item["id"])
    second = create_app(settings)
    async with second.router.lifespan_context(second):
        engine = second.state.evolution
        job = await engine.claim()
        assert job["id"] == item["id"]
        report = WorkerReport.model_validate(await evaluate_job(job, LocalTestSandbox()))
        await engine.complete(item["id"], report)
        published = await engine.publish(item["id"], "test")
        # Simulate crash after activation but before journal/proposal finalization.
        release = await engine.required("release", published["release_id"])
        release["state"] = "prepared"
        await engine.store.save_entity("release", release)
        published["state"] = "passed"
        await engine.store.save_entity("proposal", published)
    third = create_app(settings)
    async with third.router.lifespan_context(third):
        recovered = await third.state.evolution.required("proposal", item["id"])
        assert recovered["state"] == "published"
        assert third.state.evolution.registry.get("repair_demo").args[1].endswith("upper())")


async def test_invalid_artifact_and_shared_output_defaults(service):
    client, app = service
    payload = {
        "kind": "skill",
        "target": "test_skill",
        "title": "test",
        "reason": "test",
        "content": {"markdown": "---\nname: [broken\n---\nx"},
    }
    assert (await client.post("/api/evolution/proposals", json=payload)).status_code == 422
    assert "/workspace/sqlmap" not in app.state.evolution.registry.get("sqlmap_post").args
