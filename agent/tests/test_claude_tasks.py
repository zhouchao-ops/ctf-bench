import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest

from server.app import create_app
from server.claude_tasks import ClaudeTasks, command, launch_parts

pytestmark = pytest.mark.anyio


@pytest.fixture
async def claude_service(settings, tmp_path, monkeypatch):
    script = tmp_path / "claude"
    script.write_text(f"""#!{sys.executable}
import json, os, sys, time
prompt = sys.stdin.read()
if "--session-id" in sys.argv:
 session_id = sys.argv[sys.argv.index("--session-id")+1]
 print(json.dumps({{"type":"system","subtype":"init","session_id":session_id}}), flush=True)
if prompt == "service-url":
 config = json.load(open(sys.argv[sys.argv.index("--mcp-config") + 1]))
 assert config["mcpServers"]["kali-toolbox"]["url"] == "http://127.0.0.1:9876/mcp"
if prompt == "unlimited": assert "--max-turns" not in sys.argv
delta = {{"type":"text_delta","text":"开始输出\\n"}}
print(json.dumps({{"type":"stream_event","event":{{"delta":delta}}}}), flush=True)
if prompt == "wait": time.sleep(30)
if prompt == "rotate":
 for _ in range(100):
  print(json.dumps({{"type":"stream_event","event":{{"delta":delta}}}}), flush=True)
if prompt == "overflow":
 print("x" * 2000000, flush=True)
else:
 result = "完成："+prompt+"; memory="+os.environ.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY", "")
 print(json.dumps({{"type":"result","result":result,"is_error":prompt == "fail"}}),flush=True)
sys.exit(1 if prompt == "fail" else 0)
""")
    script.chmod(0o755)
    settings.claude_enabled = True
    settings.claude_command = str(script)
    settings.admin_token = "admin-test-token-123456789012345"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "mock-secret")
    monkeypatch.setenv("ANTHROPIC_MODEL", "test-model")
    monkeypatch.delenv("CLAUDE_PROMPT", raising=False)
    monkeypatch.delenv("CLAUDE_PROMPT_FILE", raising=False)
    monkeypatch.delenv("CLAUDE_COMMAND", raising=False)

    async def ready(self):
        return

    monkeypatch.setattr(ClaudeTasks, "wait_ready", ready)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
            headers={"Authorization": f"Bearer {settings.admin_token}"},
        ) as client:
            yield client, app, script


async def wait_status(client, id, statuses):
    for _ in range(300):
        item = (await client.get(f"/api/claude/tasks/{id}")).json()
        if item["status"] in statuses:
            return item
        await asyncio.sleep(0.03)
    raise AssertionError(item)


async def test_task_runs_with_custom_env_and_stream_replays(claude_service):
    client, app, script = claude_service
    body = {
        "mode": "batch",
        "prompt": "hello",
        "launch_command": f'CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 \\\n{script} --disallowedTools "WebSearch" "WebFetch"',  # noqa: E501
    }
    response = await client.post("/api/claude/tasks", json=body)
    assert response.status_code == 201, response.text
    id = response.json()["id"]
    item = await wait_status(client, id, {"completed"})
    assert item["result"] == "完成：hello; memory=1"
    assert item["exit_code"] == 0 and item["output_bytes"] > 0
    streamed = await client.get(f"/api/claude/tasks/{id}/terminal")
    events = [json.loads(x[6:]) for x in streamed.text.splitlines() if x.startswith("data: ")]
    assert "开始输出" in "".join(x.get("text", "") for x in events)
    assert events[-1]["done"] and events[-1]["status"] == "completed"
    replay = await client.get(
        f"/api/claude/tasks/{id}/terminal", params={"offset": events[-1]["offset"]}
    )
    assert '"text": ""' in replay.text
    assert (await client.get("/api/status")).json()["claude_enabled"]
    rows = (await client.get("/api/claude/tasks", params={"status": "completed"})).json()
    assert rows["total"] == 1 and "prompt" not in rows["items"][0]
    assert "mock-secret" not in streamed.text
    assert (await client.post(f"/api/claude/tasks/{id}/cancel")).status_code == 409


async def test_custom_service_port_reaches_runtime(claude_service):
    client, app, _ = claude_service
    app.state.claude_tasks.settings.agent_service_url = "http://127.0.0.1:9876/"
    response = await client.post(
        "/api/claude/tasks", json={"mode": "batch", "prompt": "service-url"}
    )
    task = await wait_status(client, response.json()["id"], {"completed", "failed"})
    assert task["status"] == "completed"


async def test_health_uses_configured_service_port(settings, monkeypatch):
    settings.agent_service_url = "http://127.0.0.1:9876/"
    urls = []

    def respond(request):
        urls.append(str(request.url))
        return httpx.Response(200)

    original = httpx.AsyncClient
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: original(transport=httpx.MockTransport(respond), **kw)
    )
    await ClaudeTasks(None, settings, None).wait_ready()
    assert urls == ["http://127.0.0.1:9876/health"]


async def test_queue_cancel_running_and_queued_and_failures(claude_service):
    client, app, _ = claude_service
    first = (
        await client.post("/api/claude/tasks", json={"mode": "batch", "prompt": "wait"})
    ).json()
    await wait_status(client, first["id"], {"running"})
    second = (
        await client.post("/api/claude/tasks", json={"mode": "batch", "prompt": "queued"})
    ).json()
    assert second["status"] == "queued"
    assert (await client.post(f"/api/claude/tasks/{second['id']}/cancel")).json()[
        "status"
    ] == "cancelled"
    assert (await client.post(f"/api/claude/tasks/{first['id']}/cancel")).json()[
        "status"
    ] == "cancelled"
    failed = (
        await client.post("/api/claude/tasks", json={"mode": "batch", "prompt": "fail"})
    ).json()
    item = await wait_status(client, failed["id"], {"failed"})
    assert item["exit_code"] == 1
    app.state.claude_tasks.settings.log_limit = 1024
    overflow = (
        await client.post("/api/claude/tasks", json={"mode": "batch", "prompt": "overflow"})
    ).json()
    item = await wait_status(client, overflow["id"], {"failed"})
    assert item["output_bytes"] >= 1_000_000 and "单条运行事件过大" in item["error"]


async def test_gateway_auth_token_and_missing_credentials(claude_service, monkeypatch):
    client, app, _ = claude_service
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    # Environment variables migrate once; settings then own the credential.
    assert (await client.get("/api/claude/status")).json()["configured"]
    config = app.state.model_service.config.model_dump(mode="json", exclude={"api_key"})
    await client.put("/api/model-service/config", json={**config, "clear_api_key": True})
    assert not (await client.get("/api/claude/status")).json()["configured"]
    assert (
        await client.post("/api/claude/tasks", json={"mode": "batch", "prompt": "hello"})
    ).status_code == 503
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "gateway-test-secret")
    assert not (await client.get("/api/claude/status")).json()["configured"]
    await client.put("/api/model-service/config", json={**config, "api_key": "new-test-secret"})
    assert (await client.get("/api/claude/status")).json()["configured"]
    response = await client.post("/api/claude/tasks", json={"mode": "batch", "prompt": "hello"})
    assert response.status_code == 201
    item = await wait_status(client, response.json()["id"], {"completed"})
    assert "gateway-test-secret" not in json.dumps(item)


async def test_shutdown_interrupts_and_restart_preserves_history(claude_service):
    client, app, _ = claude_service
    item = (await client.post("/api/claude/tasks", json={"mode": "batch", "prompt": "wait"})).json()
    await wait_status(client, item["id"], {"running"})
    await app.state.claude_tasks.close()
    assert (await client.get(f"/api/claude/tasks/{item['id']}")).json()["status"] == "interrupted"
    # New manager recovers a process record left by an unclean exit without retrying it.
    store = app.state.claude_tasks.store
    record = await app.state.claude_tasks.get(item["id"])
    record["status"] = "running"
    await store.save_entity("claude_task", record)
    manager = ClaudeTasks(store, app.state.claude_tasks.settings, app.state.claude_tasks.lock)
    await manager.open()
    assert (await manager.get(item["id"]))["status"] == "interrupted"
    await manager.close()


async def test_access_validation(claude_service):
    client, app, _ = claude_service
    for path in ["/api/claude/tasks", "/api/claude/tasks/nope/terminal"]:
        assert (
            await client.get(
                path,
                headers={"Authorization": f"Bearer {app.state.claude_tasks.settings.mcp_token}"},
            )
        ).status_code == 401
    assert (
        await client.post("/api/claude/tasks", json={"mode": "batch", "prompt": " "})
    ).status_code == 422
    assert (
        await client.post(
            "/api/claude/tasks",
            json={"mode": "batch", "prompt": "x", "launch_command": 'claude --model "x"'},
        )
    ).status_code == 422


async def test_disabled_instance(service):
    plain, _ = service
    assert not (await plain.get("/api/claude/status")).json()["available"]
    assert (
        await plain.post("/api/claude/tasks", json={"mode": "batch", "prompt": "x"})
    ).status_code == 503


async def test_custom_command_quotes_and_assignments_are_literal():
    words, overrides = launch_parts(
        'CLAUDE_CODE_DISABLE_AUTO_MEMORY=1 \\\nCLAUDE_CODE_DISABLE_CLAUDE_MDS=1 CLAUDE_CODE_SKIP_PROMPT_HISTORY=1 claude --disallowedTools "WebSearch" "WebFetch"'  # noqa: E501
    )
    assert words == ["claude", "--disallowedTools", "WebSearch", "WebFetch"]
    assert overrides == {
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
        "CLAUDE_CODE_DISABLE_CLAUDE_MDS": "1",
        "CLAUDE_CODE_SKIP_PROMPT_HISTORY": "1",
    }
    args, _ = command(
        {},
        Path("/tmp/config"),
        {
            "launch_command": "claude --disallowedTools WebSearch",
            "max_turns": 12,
            "model": "custom",
        },
    )
    assert args[args.index("--model") + 1] == "custom"
    assert args[args.index("--max-turns") + 1] == "12"


async def test_unlimited_turns_omit_cli_limit(claude_service, monkeypatch):
    client, _, _ = claude_service
    monkeypatch.setenv("CLAUDE_MAX_TURNS", "0")
    assert (await client.get("/api/claude/status")).json()["max_turns"] == 0
    response = await client.post(
        "/api/claude/tasks", json={"mode": "batch", "prompt": "unlimited", "max_turns": 0}
    )
    assert response.status_code == 201
    item = await wait_status(client, response.json()["id"], {"completed"})
    assert item["max_turns"] == 0
    for value in [-1]:
        response = await client.post(
            "/api/claude/tasks", json={"mode": "batch", "prompt": "bad", "max_turns": value}
        )
        assert response.status_code == 422


async def test_followups_resume_native_session_without_prompt_growth(claude_service):
    client, app, _ = claude_service
    first = (
        await client.post("/api/agent/tasks", json={"prompt": "remember initial context"})
    ).json()
    previous = await wait_status(client, first["id"], {"completed"})
    for index in range(3):
        result = await client.post(
            f"/api/agent/tasks/{previous['id']}/continue", json={"prompt": f"turn {index}"}
        )
        assert result.status_code == 201, result.text
        current = await wait_status(client, result.json()["id"], {"completed"})
        assert current["prompt"] == f"turn {index}"
        assert current["resume_session_id"] == previous["session_id"]
        assert current["session_id"] != previous["session_id"]
        args, _ = command({}, Path("/tmp/mcp.json"), current)
        assert "--no-session-persistence" not in args
        assert args[args.index("--resume") + 1] == previous["session_id"]
        assert "--fork-session" in args and current["session_ready"]
        previous = current
    assert not app.state.model_service.sessions  # Running-job credentials are revoked.


async def test_model_switch_is_blocked_until_job_finishes(claude_service):
    client, app, _ = claude_service
    item = (await client.post("/api/agent/tasks", json={"prompt": "wait"})).json()
    await wait_status(client, item["id"], {"running"})
    changed = await client.put("/api/model-service/config", json={"model": "other"})
    assert changed.status_code == 409
    assert app.state.model_service.config.model == "test-model"
    await client.post(f"/api/agent/tasks/{item['id']}/cancel")


async def test_log_rotation_does_not_interrupt_long_conversation(claude_service):
    client, app, _ = claude_service
    manager = app.state.claude_tasks
    manager.settings.log_limit = 1024
    item = (await client.post("/api/agent/tasks", json={"prompt": "rotate"})).json()
    finished = await wait_status(client, item["id"], {"completed", "failed"})
    assert finished["status"] == "completed" and finished["result"].startswith("完成：rotate")
    assert finished["output_bytes"] > manager.settings.log_limit
    logs = list(manager.directory.glob(item["id"] + ".log*"))
    assert len(logs) == 3 and all(p.stat().st_size <= 1024 for p in logs)
