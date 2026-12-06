import asyncio
import sys
import time

import httpx
import pytest
from fastmcp import Client

from server.app import create_app
from server.knowledge import Document

pytestmark = pytest.mark.anyio


def tool(name="test_echo", code="import sys; print(sys.argv[1])"):
    return {
        "name": name,
        "title": "测试工具",
        "description": "test",
        "group": "测试",
        "command": sys.executable,
        "args": ["-c", code, "{{text}}"],
        "input_schema": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        },
        "timeout": 2,
    }


async def test_auth_and_origin(service):
    client, _ = service
    assert (await client.get("/health", headers={"Authorization": ""})).status_code == 200
    for path in ("/api/tools", "/mcp"):
        assert (await client.get(path, headers={"Authorization": ""})).status_code == 401
    assert (
        await client.get("/api/tools", headers={"Origin": "https://evil.example"})
    ).status_code == 403
    assert (await client.get("/api/tools", headers={"Host": "evil.example"})).status_code == 403


async def test_direct_console_preserves_service_credentials_and_origin_checks(settings):
    settings.console_no_auth = True
    settings.admin_token = "admin-test-credential-123456789"
    settings.worker_token = "worker-test-credential-123456789"
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            for path in ("/api/status", "/api/tools", "/api/agent/status", "/api/agent/tasks"):
                assert (await client.get(path)).status_code == 200
            assert (
                await client.get("/api/status", headers={"Authorization": "Bearer stale-token"})
            ).status_code == 200
            for path in ("/mcp", "/api/evolution/worker/tasks", "/api/evolution/agent/tasks"):
                assert (await client.get(path)).status_code == 401
            assert (await client.post("/api/events", json={})).status_code == 401
            assert (
                await client.post(
                    "/api/tools", json=tool(), headers={"Origin": "https://evil.example"}
                )
            ).status_code == 403
            assert (
                await client.get("/api/status", headers={"Host": "evil.example"})
            ).status_code == 403
            assert (await client.post("/api/tools", json=tool())).status_code == 201
            assert (await client.delete("/api/tools/test_echo")).status_code == 200


async def test_direct_console_can_create_and_cancel_task(settings, monkeypatch):
    settings.console_no_auth = True
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        monkeypatch.setattr(
            app.state.claude_tasks, "info",
            lambda: {"available": True, "configured": True, "model": ""},
        )
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            response = await client.post("/api/agent/tasks", json={"prompt": "连接确认"})
            assert response.status_code == 201
            task = response.json()
            assert (await client.get(f"/api/agent/tasks/{task['id']}")).status_code == 200
            assert (
                await client.post(f"/api/agent/tasks/{task['id']}/cancel")
            ).json()["status"] == "cancelled"
            assert (await client.get(f"/api/agent/tasks/{task['id']}/activity")).json()["done"]


async def test_tool_crud_and_mcp_publish(service):
    client, app = service
    body = tool()
    assert (await client.post("/api/tools", json=body)).status_code == 201
    assert (await client.post("/api/tools", json=body)).status_code == 409
    async with Client(app.state.bridge.server) as mcp:
        tools = await mcp.list_tools()
        assert "test_echo" in [t.name for t in tools]
        result = await mcp.call_tool("test_echo", {"text": "hello"})
        assert result.structured_content["stdout"] == "hello\n"
        assert not result.is_error
        await client.patch("/api/tools/test_echo", json={"enabled": False})
        assert "test_echo" not in [t.name for t in await mcp.list_tools()]
    assert (
        await client.post("/api/tools/test_echo/run", json={"arguments": {"text": "x"}})
    ).status_code == 422
    body["title"] = "已编辑"
    assert (await client.put("/api/tools/test_echo", json=body)).status_code == 200
    await client.delete("/api/tools/test_echo")
    assert "test_echo" not in [t["name"] for t in (await client.get("/api/tools")).json()]


async def test_validation_and_no_shell_interpolation(service, settings):
    client, _ = service
    await client.post("/api/tools", json=tool())
    path = settings.workspace_dir / "must-not-exist"
    value = f"$(touch {path}); echo injected"
    result = (
        await client.post("/api/tools/test_echo/run", json={"arguments": {"text": value}})
    ).json()
    assert result["stdout"] == value + "\n"
    assert not path.exists()
    assert (
        await client.post("/api/tools/test_echo/run", json={"arguments": {"text": 9}})
    ).status_code == 422
    assert (
        await client.post("/api/tools/test_echo/run", json={"arguments": {"text": "x", "extra": 1}})
    ).status_code == 422
    body = tool("bad_schema")
    body["input_schema"]["type"] = "invalid"
    assert (await client.post("/api/tools", json=body)).status_code == 422


async def test_timeout_output_limit_and_mcp_errors(service):
    client, app = service
    body = tool("slow_tool", "import time; time.sleep(30)")
    body["timeout"] = 1
    await client.post("/api/tools", json=body)
    start = time.monotonic()
    result = (
        await client.post("/api/tools/slow_tool/run", json={"arguments": {"text": "x"}})
    ).json()
    assert result["status"] == "timeout"
    assert time.monotonic() - start < 4
    await client.post("/api/tools", json=tool("large_tool", "print('x'*100000)"))
    result = (
        await client.post("/api/tools/large_tool/run", json={"arguments": {"text": "x"}})
    ).json()
    assert len(result["stdout"]) == 1024
    assert result["truncated"]
    await client.post("/api/tools", json=tool("fail_tool", "import sys; sys.exit(7)"))
    async with Client(app.state.bridge.server) as mcp:
        result = await mcp.call_tool("fail_tool", {"text": "x"}, raise_on_error=False)
        assert result.is_error
        assert result.structured_content["exit_code"] == 7


async def test_token_not_in_child_environment(service):
    client, _ = service
    await client.post(
        "/api/tools",
        json=tool("env_tool", "import os; print(os.environ.get('KALI_MCP_TOKEN', 'absent'))"),
    )
    result = (
        await client.post("/api/tools/env_tool/run", json={"arguments": {"text": "x"}})
    ).json()
    assert result["stdout"] == "absent\n"


async def test_toolsets_bulk_toggle_and_membership(service):
    client, _ = service
    body = {"id": "test_set", "name": "工具集", "tools": ["whois_lookup", "dns_lookup"]}
    assert (await client.post("/api/toolsets", json=body)).status_code == 201
    await client.patch("/api/toolsets/test_set", json={"enabled": False})
    tools = (await client.get("/api/tools")).json()
    assert all(not t["enabled"] for t in tools if t["name"] in body["tools"])
    await client.delete("/api/tools/whois_lookup")
    assert (await client.get("/api/toolsets")).json()[0]["tools"] == ["dns_lookup"]
    await client.delete("/api/toolsets/test_set")
    assert "dns_lookup" in [t["name"] for t in (await client.get("/api/tools")).json()]


async def test_knowledge_adapter_boundary(service):
    client, app = service
    source = {
        "id": "test_kb",
        "name": "测试知识库",
        "adapter": "custom",
        "config": {},
        "enabled": False,
    }
    assert (await client.post("/api/knowledge", json=source)).status_code == 201
    assert (await client.get("/api/knowledge")).json()[0]["available"] is False
    source["enabled"] = True
    assert (await client.put("/api/knowledge/test_kb", json=source)).status_code == 422

    class Adapter:
        async def search(self, query, limit, config):
            return [Document(id="doc", text=query, metadata={"source": "test"})][:limit]

    app.state.knowledge.register("custom", Adapter())
    assert (await client.put("/api/knowledge/test_kb", json=source)).status_code == 200
    result = (await client.post("/api/knowledge/test_kb/search", json={"query": "hello"})).json()
    assert result[0]["text"] == "hello"
    async with Client(app.state.bridge.server) as mcp:
        result = await mcp.call_tool("knowledge_search", {"source_id": "test_kb", "query": "query"})
        assert result.structured_content["documents"][0]["text"] == "query"


async def test_persistence(settings):
    async def open_app():
        return create_app(settings)

    first = await open_app()
    async with first.router.lifespan_context(first):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=first),
            base_url="http://testserver",
            headers={"Authorization": f"Bearer {settings.mcp_token}"},
        ) as client:
            await client.post("/api/tools", json=tool())
            await client.post("/api/tools/test_echo/run", json={"arguments": {"text": "hello"}})
            await client.post(
                "/api/toolsets", json={"id": "saved_set", "name": "saved", "tools": ["test_echo"]}
            )
    second = await open_app()
    async with second.router.lifespan_context(second):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=second),
            base_url="http://testserver",
            headers={"Authorization": f"Bearer {settings.mcp_token}"},
        ) as client:
            assert "test_echo" in [t["name"] for t in (await client.get("/api/tools")).json()]
            assert (await client.get("/api/toolsets")).json()[0]["id"] == "saved_set"
            runs = (await client.get("/api/runs")).json()
            result = (await client.get(f"/api/runs/{runs['items'][0]['id']}")).json()
            assert result["result"]["stdout"].strip() == "hello"


async def test_cancellation_records_result(service):
    client, app = service
    await client.post("/api/tools", json=tool("cancel_tool", "import time; time.sleep(30)"))
    task = asyncio.create_task(app.state.bridge.runner.run("cancel_tool", {"text": "x"}))
    await asyncio.sleep(0.15)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert app.state.bridge.runner.active == 0
    runs = (await client.get("/api/runs")).json()
    assert runs["items"][0]["status"] == "cancelled"
