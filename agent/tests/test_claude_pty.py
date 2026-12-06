import json
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from server.app import create_app
from server.claude_tasks import ClaudeTasks, terminal_command


@pytest.fixture
def terminal_service(settings, tmp_path, monkeypatch):
    executable = tmp_path / "claude"
    executable.write_text(
        "#!" + sys.executable + "\n" + Path("tests/fixtures/fake_claude_terminal.py").read_text()
    )
    executable.chmod(0o755)
    settings.claude_enabled = True
    settings.claude_command = str(executable)
    settings.admin_token = "pty-admin-test-token-123456789012345"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    monkeypatch.setenv("ANTHROPIC_MODEL", "test-model")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude-config"))
    for name in ["CLAUDE_PROMPT", "CLAUDE_PROMPT_FILE", "CLAUDE_COMMAND"]:
        monkeypatch.delenv(name, raising=False)

    async def ready(self):
        pass

    monkeypatch.setattr(ClaudeTasks, "wait_ready", ready)
    app = create_app(settings)
    with TestClient(app, headers={"Authorization": "Bearer " + settings.admin_token}) as client:
        yield client, app, settings


def create(client, **values):
    response = client.post("/api/claude/tasks", json={"prompt": "hello", **values})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def authenticate(ws, settings, **extra):
    ws.send_json({"token": settings.admin_token, "cols": 90, "rows": 30, **extra})


def receive_until(ws, text=None, event=None):
    data = b""
    for _ in range(100):
        message = ws.receive()
        assert message["type"] != "websocket.close", message
        if message.get("bytes") is not None:
            data += message["bytes"]
            if text and text.encode() in data:
                return data
        elif message.get("text"):
            frame = json.loads(message["text"])
            if frame.get("type") == event:
                return frame
    raise AssertionError("expected terminal response")


def wait_status(client, id, expected):
    for _ in range(100):
        task = client.get(f"/api/claude/tasks/{id}").json()
        if task["status"] == expected:
            return task
        time.sleep(0.03)
    raise AssertionError(task)


def test_pty_input_resize_reconnect_exit_and_raw_replay(terminal_service):
    client, app, settings = terminal_service
    id = create(client)
    url = f"/api/claude/tasks/{id}/terminal/ws"
    with client.websocket_connect(url) as ws:
        authenticate(ws, settings)
        ready = receive_until(ws, event="ready")
        if not ready["interactive"]:
            ready = receive_until(ws, event="ready")
        assert ready["interactive"]
        ws.send_json({"type": "input", "data": "hello again\r"})
        assert b"reply: hello again" in receive_until(ws, text="reply: hello again")
        ws.send_json({"type": "resize", "cols": 72, "rows": 22})
        ws.send_json({"type": "input", "data": "/size\r"})
        assert b"size=72x22" in receive_until(ws, text="size=72x22")
    assert client.get(f"/api/claude/tasks/{id}").json()["status"] == "running"
    with client.websocket_connect(url) as ws:
        authenticate(ws, settings)
        replay = receive_until(ws, text="reply: hello again")
        assert b"\x1b[34mClaude CLI test\x1b[0m" in replay
        receive_until(ws, event="ready")
        ws.send_json({"type": "input", "data": "/exit\r"})
        assert receive_until(ws, event="done")["status"] == "completed"
    task = wait_status(client, id, "completed")
    assert task["max_turns"] == 0 and task["exit_code"] == 0
    assert app.state.claude_tasks.pty is None
    with client.websocket_connect(url) as ws:
        authenticate(ws, settings)
        assert b"Session ended" in receive_until(ws, text="Session ended")
        assert receive_until(ws, event="done")["status"] == "completed"


def test_terminal_socket_auth_origin_validation_and_cancel(terminal_service):
    client, _, settings = terminal_service
    id = create(client)
    url = f"/api/claude/tasks/{id}/terminal/ws"
    for token in ["wrong", settings.mcp_token]:
        with client.websocket_connect(url) as ws:
            ws.send_json({"token": token})
            with pytest.raises(WebSocketDisconnect) as error:
                ws.receive_json()
            assert error.value.code == 1008
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(url, headers={"Origin": "https://untrusted.example"}):
            pass
    with client.websocket_connect(url) as ws:
        authenticate(ws, settings)
        receive_until(ws, event="ready")
        ws.send_json({"type": "resize", "cols": -1, "rows": 22})
        assert ws.receive()["code"] == 1008
    client.post(f"/api/claude/tasks/{id}/cancel")
    wait_status(client, id, "cancelled")
    for body in [{"max_turns": 50}, {"launch_command": "claude -p"}]:
        assert client.post("/api/claude/tasks", json={"prompt": "hello", **body}).status_code == 422


def test_terminal_overflow_and_shutdown(terminal_service):
    client, app, _ = terminal_service
    app.state.claude_tasks.settings.log_limit = 1024
    id = create(client, prompt="overflow")
    task = wait_status(client, id, "failed")
    assert task["output_bytes"] == 1024 and "日志上限" in task["error"]
    id = create(client)
    wait_status(client, id, "running")
    client.portal.call(app.state.claude_tasks.close)
    assert client.get(f"/api/claude/tasks/{id}").json()["status"] == "interrupted"


def test_terminal_command_is_interactive_and_keeps_user_options():
    args, env = terminal_command(
        {},
        Path("/tmp/mcp.json"),
        {
            "launch_command": "CLAUDE_CODE_SKIP_PROMPT_HISTORY=1 claude "
            '--disallowedTools "WebSearch" "WebFetch"',
            "model": "model-name",
        },
    )
    assert "--output-format" not in args and "-p" not in args and "--max-turns" not in args
    assert "--permission-mode" not in args
    assert "WebFetch" in args and env["CLAUDE_CODE_SKIP_PROMPT_HISTORY"] == "1"


def test_terminal_binary_mouse_reports_keep_high_bytes(terminal_service):
    client, _, settings = terminal_service
    id = create(client, prompt="mouse-test")
    with client.websocket_connect(f"/api/claude/tasks/{id}/terminal/ws") as ws:
        authenticate(ws, settings)
        receive_until(ws, text="Mouse test ready")
        report = b"\x1b[M \xc8\x90"
        ws.send_bytes(report)
        assert report.hex().encode() in receive_until(ws, text="BYTES:")
        ws.send_bytes(b"x" * 32769)
        while (message := ws.receive())["type"] != "websocket.close":
            pass
        assert message["code"] == 1008
    client.post(f"/api/claude/tasks/{id}/cancel")
