import json

import pytest

from server.agent_events import ActivityWriter, read_activity


def message(kind, blocks):
    return {"type": kind, "message": {"content": blocks}}


def test_submission_is_not_inferred_from_prose_or_completion(tmp_path):
    writer = ActivityWriter(tmp_path / "events")
    writer.consume(message("assistant", [{"type": "text", "text": "flag 提交成功 success"}]))
    writer.consume({"type": "result", "is_error": False, "result": "完成"})
    events = read_activity(writer.path)["items"]
    assert all(x["state"] != "success" for x in events)
    assert events[-1]["state"] == "idle"


@pytest.mark.parametrize(("result", "state"), [(True, "success"), (False, "failure")])
def test_structured_submission_drives_avatar(tmp_path, result, state):
    writer = ActivityWriter(tmp_path / "events")
    writer.consume(message("assistant", [{"type": "tool_use", "id": "1", "name": "submit_flag"}]))
    writer.consume(
        message(
            "user",
            [
                {
                    "type": "tool_result",
                    "tool_use_id": "1",
                    "content": [{"type": "text", "text": json.dumps({"correct": result})}],
                }
            ],
        )
    )
    events = read_activity(writer.path)["items"]
    assert events[-1]["state"] == state
    assert events[-1]["kind"] == "submission"


def test_events_reconnect_without_duplicates_and_wait_for_partial_line(tmp_path):
    writer = ActivityWriter(tmp_path / "events")
    writer.emit("reading", "status", "读取题目")
    first = read_activity(writer.path)
    writer.emit("hint", "tool", "获取提示", "knowledge_search")
    second = read_activity(writer.path, first["cursor"])
    assert len(second["items"]) == 1
    assert second["items"][0]["state"] == "hint"
    with writer.path.open("ab") as target:
        target.write(b'{"state":')
    assert read_activity(writer.path, second["cursor"])["cursor"] == second["cursor"]


def test_runtime_banners_not_presented_and_text_deltas_not_duplicated(tmp_path):
    writer = ActivityWriter(tmp_path / "events")
    writer.consume({"type": "system", "message": "Claude Code"})
    writer.consume(
        {"type": "stream_event", "event": {"delta": {"type": "text_delta", "text": "hello"}}}
    )
    writer.consume(message("assistant", [{"type": "text", "text": "hello"}]))
    assert [x["text"] for x in read_activity(writer.path)["items"]] == ["hello"]


def test_final_answer_is_not_repeated_after_streaming(tmp_path):
    writer = ActivityWriter(tmp_path / "events")
    writer.consume(
        {"type": "stream_event", "event": {"delta": {"type": "text_delta", "text": "结果为 100"}}}
    )
    writer.consume(message("assistant", [{"type": "text", "text": "结果为 100"}]))
    writer.consume({"type": "result", "result": "结果为 100", "is_error": False})
    assert [x["text"] for x in read_activity(writer.path)["items"]] == ["结果为 100"]


def test_provider_failure_is_visible_without_success_state(tmp_path):
    writer = ActivityWriter(tmp_path / "events")
    writer.consume({"type": "result", "is_error": True, "errors": ["模型连接超时"]})
    event = read_activity(writer.path)["items"][-1]
    assert event["kind"] == "warning"
    assert event["text"] == "模型连接超时"
    assert event["state"] == "idle"


def test_benchmark_http_submission_and_hint(tmp_path):
    writer = ActivityWriter(tmp_path / "events")
    writer.tool(
        {
            "name": "Bash",
            "id": "hint",
            "input": {
                "command": "curl https://example.invalid/openapi/v1/challenges/hint?unique_code=1"
            },
        }
    )
    assert writer.state == "hint"
    writer.tool(
        {
            "name": "http_request",
            "id": "submit",
            "input": {"url": "https://example.invalid/openapi/v1/challenges/submit"},
        }
    )
    writer.result(
        {
            "tool_use_id": "submit",
            "content": json.dumps(
                {"status": "success", "stdout": json.dumps({"data": {"correct": False}})}
            ),
        }
    )
    assert writer.state == "failure"


def test_negative_verdict_wins_over_transport_success(tmp_path):
    writer = ActivityWriter(tmp_path / "events")
    writer.tool({"name": "submit_flag", "id": "submit"})
    writer.result(
        {"tool_use_id": "submit", "content": json.dumps({"correct": False, "status": "success"})}
    )
    assert writer.state == "failure"
    writer.consume({"type": "result", "result": "本轮结束"})
    assert writer.state == "failure"


@pytest.mark.anyio
async def test_agent_api_authentication_and_branding(service, monkeypatch):
    client, app = service
    response = await client.get("/api/agent/tasks", headers={"Authorization": ""})
    assert response.status_code == 401
    status = (await client.get("/api/agent/status")).json()
    assert status["name"] == "启明"
    assert "launch_command" not in status
    response = await client.post("/api/agent/tasks", json={"prompt": "hello"})
    assert response.status_code == 503
    assert "Claude" not in response.text
    manager = app.state.claude_tasks
    monkeypatch.setattr(
        manager, "info", lambda: {"available": True, "configured": True, "model": ""}
    )
    task = (await client.post("/api/agent/tasks", json={"prompt": "hello"})).json()
    assert task["mode"] == "batch"
    assert "model" not in task and "launch_command" not in task
    result = await client.post(f"/api/agent/tasks/{task['id']}/continue", json={"prompt": "more"})
    assert result.status_code == 409
    assert (await client.post(f"/api/agent/tasks/{task['id']}/cancel")).status_code == 200
    manager.active_id = task["id"]
    assert not (await client.get(f"/api/agent/tasks/{task['id']}/activity")).json()["done"]
    manager.active_id = None
    assert (await client.get(f"/api/agent/tasks/{task['id']}/activity")).json()["done"]
    assert (
        await client.post(f"/api/agent/tasks/{task['id']}/continue", json={"prompt": "more"})
    ).status_code == 201


def test_compaction_updates_actual_avatar_state(tmp_path):
    writer = ActivityWriter(tmp_path / "events")
    writer.consume({"type": "system", "subtype": "status", "status": "compacting"})
    assert writer.state == "thinking"
    writer.consume({"type": "system", "subtype": "compact_boundary"})
    assert "上下文压缩完成" in (tmp_path / "events").read_text()
