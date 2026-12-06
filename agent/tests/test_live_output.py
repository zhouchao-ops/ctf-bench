"""Regression coverage for timeout, detached jobs, incremental logs and optional argv."""

import asyncio
import json
import sys
from uuid import uuid4

import pytest
from fastmcp import Client

from server.models import ToolSpec
from server.output import output_path
from server.registry import Registry
from server.store import Store

pytestmark = pytest.mark.anyio


def command(code, timeout=2, name="live_test"):
    return {
        "name": name,
        "title": "Live test",
        "description": "test",
        "command": sys.executable,
        "args": ["-c", code],
        "timeout": timeout,
    }


async def until(predicate, seconds=3):
    async with asyncio.timeout(seconds):
        while True:
            result = await predicate()
            if result:
                return result
            await asyncio.sleep(0.03)


async def test_timeout_preserves_unbuffered_output_and_graceful_flush(service):
    client, app = service
    code = (
        "import sys,time,signal; "
        "signal.signal(signal.SIGTERM, lambda *_: (print('final'),sys.exit(0))); "
        "print('first'); print('error',file=sys.stderr); time.sleep(30)"
    )
    await client.post("/api/tools", json=command(code, timeout=1))
    response = (await client.post("/api/tools/live_test/run", json={"arguments": {}})).json()
    assert response["status"] == "timeout"
    assert response["stdout"] == "first\nfinal\n"
    assert response["stderr"] == "error\n"
    row = (await client.get(f"/api/runs/{response['id']}")).json()
    assert row["result"]["stdout"] == response["stdout"]
    output = (await client.get(f"/api/runs/{response['id']}/output")).json()
    assert output["eof"] and output["text"] == response["stdout"]
    assert (await client.get(f"/api/runs/{response['id']}/download")).text == response["stdout"]


async def test_background_preview_arrives_before_completion(service):
    client, app = service
    await client.post(
        "/api/tools", json=command("import time; print('first'); time.sleep(.9); print('last')", 3)
    )
    response = await client.post("/api/tools/live_test/start", json={"arguments": {}})
    assert response.status_code == 202
    id = response.json()["id"]

    async def partial():
        row = (await client.get(f"/api/runs/{id}")).json()
        return row if row["result"].get("stdout") == "first\n" else None

    row = await until(partial)
    assert row["status"] == "running"
    prefix = (await client.get(f"/api/runs/{id}/output")).json()
    assert prefix["text"] == "first\n" and not prefix["eof"]

    async def complete():
        row = (await client.get(f"/api/runs/{id}")).json()
        return row if row["status"] == "success" else None

    await until(complete)
    tail = (
        await client.get(f"/api/runs/{id}/output", params={"offset": prefix["next_offset"]})
    ).json()
    assert tail["text"] == "last\n" and tail["eof"]


async def test_mcp_returns_job_and_supports_incremental_retrieval(service):
    client, app = service
    app.state.bridge.runner.settings.mcp_wait_seconds = 0.05
    await client.post(
        "/api/tools", json=command("import time; print('begin'); time.sleep(.5); print('end')")
    )
    async with Client(app.state.bridge.server) as mcp:
        response = await mcp.call_tool("live_test", {})
        assert not response.is_error
        body = response.structured_content
        assert body["status"] in {"queued", "running"} and "next_step" in body

        async def complete():
            result = await mcp.call_tool("toolbox_run_status", {"run_id": body["id"]})
            return (
                result.structured_content
                if result.structured_content["status"] == "success"
                else None
            )

        result = await until(complete)
        assert result["stdout"] == "begin\nend\n"
        output = await mcp.call_tool("toolbox_run_output", {"run_id": body["id"]})
        assert output.structured_content["text"] == result["stdout"]
        listing = await mcp.call_tool("toolbox_runs", {})
        assert listing.structured_content["items"][0]["id"] == body["id"]


async def test_client_cancellation_does_not_kill_detached_job(service):
    client, app = service
    runner = app.state.bridge.runner
    await client.post(
        "/api/tools", json=command("import time; print('kept'); time.sleep(.4); print('done')")
    )
    request = asyncio.create_task(runner.call("live_test", {}))

    async def launched():
        return next(iter(runner.jobs), None)

    id = await until(launched)
    request.cancel()
    await asyncio.gather(request, return_exceptions=True)

    async def finished():
        result = await runner.status(id)
        return result if result.status == "success" else None

    result = await until(finished)
    assert result.stdout == "kept\ndone\n"


async def test_cancel_queued_and_running_retains_output_and_releases_leases(service):
    client, app = service
    runner = app.state.bridge.runner
    spec = command("import time; print('ready'); time.sleep(30)", 60)
    spec["resource_locks"] = ["exclusive"]
    await client.post("/api/tools", json=spec)
    first = await runner.submit("live_test", {})

    async def ready():
        result = await runner.status(first)
        return result if result.stdout == "ready\n" else None

    await until(ready)
    second = await runner.submit("live_test", {})
    assert (await runner.status(second)).status == "queued"
    assert (await runner.cancel(second)).status == "cancelled"
    result = await runner.cancel(first)
    assert result.status == "cancelled" and result.stdout == "ready\n"
    assert runner.pending == 0 and runner.active == 0 and not runner.tasks.leases


async def test_large_output_is_not_lost_when_preview_is_truncated(service):
    client, app = service
    await client.post(
        "/api/tools", json=command("import sys; sys.stdout.write('BEGIN'+('中'*5000)+'END')")
    )
    response = (await client.post("/api/tools/live_test/run", json={"arguments": {}})).json()
    assert response["truncated"] and not response["output_truncated"]
    assert response["stdout"].endswith("END")
    offset = 0
    text = ""
    while True:
        chunk = await app.state.bridge.runner.output(response["id"], offset=offset, limit=257)
        text += chunk["text"]
        if chunk["eof"]:
            break
        assert chunk["next_offset"] > offset
        offset = chunk["next_offset"]
    assert text == "BEGIN" + "中" * 5000 + "END"
    assert response["stdout_bytes"] == len(text.encode())


async def test_log_limit_explicit_and_never_blocks_process(service):
    client, app = service
    app.state.bridge.runner.settings.log_limit = 4096
    await client.post("/api/tools", json=command("import sys; sys.stdout.write('x'*20000)"))
    result = (await client.post("/api/tools/live_test/run", json={"arguments": {}})).json()
    assert result["status"] == "success" and result["output_truncated"]
    response = await client.get(f"/api/runs/{result['id']}/download")
    assert len(response.content) == 4096 and result["stdout_bytes"] == 20000


async def test_restart_keeps_latest_spooled_output_and_queued_records(tmp_path):
    store = Store(tmp_path / "toolbox.db", 100, output_limit=1024)
    await store.open()
    id, queued = uuid4().hex, uuid4().hex
    await store.start(id, "tool", "tool", "mcp", {}, None)
    await store.progress(
        id, {"id": id, "status": "running", "stdout": "old", "stderr": "", "duration_ms": 12}
    )
    await store.start(queued, "tool", "tool", "mcp", {}, None, status="queued")
    store.logs_dir.mkdir()
    output_path(store.logs_dir, id, "stdout").write_text("newest output\n")
    await store.close()
    await store.open()
    try:
        row = await store.run(id)
        assert row["status"] == "cancelled" and row["result"]["stdout"] == "newest output\n"
        assert "interruption" in row["result"]
        assert (await store.run(queued))["status"] == "cancelled"
    finally:
        await store.close()


async def test_optional_argument_groups_and_defaults_execute_correctly(service):
    client, app = service
    body = command("import sys,json; print(json.dumps(sys.argv[1:]))")
    body["input_schema"] = {
        "type": "object",
        "properties": {
            "count": {"type": "integer"},
            "verbose": {"type": "boolean"},
            "label": {"type": "string"},
            "defaulted": {"type": "string", "default": "fallback"},
        },
        "additionalProperties": False,
    }
    body["args"] += [
        {"when": "count", "args": ["--count", "{{count}}"]},
        {"when": "verbose", "args": ["--verbose"]},
        {"when": "label", "args": ["--label", "{{label}}"]},
        {"when": "defaulted", "args": ["--default", "{{defaulted}}"]},
    ]
    assert (await client.post("/api/tools", json=body)).status_code == 201
    result = (await client.post("/api/tools/live_test/run", json={"arguments": {}})).json()
    assert json.loads(result["stdout"]) == ["--default", "fallback"]
    result = (
        await client.post(
            "/api/tools/live_test/run",
            json={"arguments": {"count": 0, "verbose": False, "label": ""}},
        )
    ).json()
    assert json.loads(result["stdout"]) == ["--count", "0", "--label", "", "--default", "fallback"]
    result = (
        await client.post("/api/tools/live_test/run", json={"arguments": {"verbose": True}})
    ).json()
    assert "--verbose" in json.loads(result["stdout"])
    assert (
        await client.post("/api/tools/live_test/run", json={"arguments": {"count": "wrong"}})
    ).status_code == 422


async def test_optional_positional_and_inline_tokens():
    spec = ToolSpec(
        name="optional",
        title="test",
        description="test",
        command="echo",
        args=["hello", "{{value}}", "--label={{value}}"],
        input_schema={
            "type": "object",
            "properties": {"value": {"type": "string"}},
            "additionalProperties": False,
        },
    )
    assert Registry.argv(spec, Registry.arguments(spec, {})) == ["echo", "hello"]
    assert Registry.argv(spec, Registry.arguments(spec, {"value": "ok"})) == [
        "echo",
        "hello",
        "ok",
        "--label=ok",
    ]
    spec.args = ["--label", "{{value}}"]
    with pytest.raises(ValueError, match="参数组"):
        Registry.argv(spec, {})
