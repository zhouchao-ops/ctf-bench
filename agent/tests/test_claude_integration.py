import json

import pytest

from scripts.claude_hook import process
from scripts.install_claude_hooks import install
from scripts.sync_claude_artifacts import sync


def test_hook_preserves_input_and_never_grants_permissions():
    payload = {
        "hook_event_name": "PreToolUse",
        "session_id": "session",
        "agent_id": "agent",
        "tool_use_id": "call",
        "tool_name": "mcp__kali-toolbox__echo",
        "tool_input": {"text": "hello"},
    }
    output, event = process(payload, {"KALI_TASK_ID": "task"})
    updated = output["hookSpecificOutput"]
    assert updated["updatedInput"]["text"] == "hello"
    assert updated["updatedInput"]["_context"] == {
        "session_id": "session",
        "agent_id": "agent",
        "task_id": "task",
        "tool_call_id": "call",
    }
    assert "permissionDecision" not in updated and event is None
    payload["tool_name"] = "mcp__kali-toolbox__evolution_propose"
    assert process(payload, {}) == (None, None)


def test_hook_redacts_and_deduplicates_failures():
    payload = {
        "hook_event_name": "PostToolUse",
        "session_id": "s",
        "tool_use_id": "call",
        "tool_name": "mcp__kali-toolbox__echo",
        "tool_response": {"isError": True, "stderr": "token=private password=hidden"},
    }
    _, event = process(payload, {})
    assert event["event"] == "PostToolUseFailure"
    assert "private" not in event["summary"] and "hidden" not in event["summary"]
    assert process(payload, {})[1]["id"] == event["id"]


def test_installer_is_idempotent_and_preserves_hooks(tmp_path):
    path = tmp_path / ".claude/settings.local.json"
    path.parent.mkdir()
    prior = {
        "permissions": {"deny": ["Bash(rm *)"]},
        "hooks": {"PreToolUse": [{"hooks": [{"type": "command", "command": "echo custom"}]}]},
    }
    path.write_text(json.dumps(prior))
    install(tmp_path)
    first = path.read_text()
    install(tmp_path)
    assert path.read_text() == first
    result = json.loads(first)
    assert result["permissions"] == prior["permissions"]
    assert len(result["hooks"]["PreToolUse"]) == 2
    assert (tmp_path / ".claude/skills/toolbox-evolve/SKILL.md").exists()


def test_artifact_sync_preview_conflict_and_rollback(tmp_path):
    artifact = {
        "kind": "skill",
        "target": "example",
        "content": {"markdown": "---\nname: example\n---\ntext"},
    }
    sync(tmp_path, [artifact])
    target = tmp_path / ".claude/skills/example/SKILL.md"
    assert not target.exists()
    sync(tmp_path, [artifact], apply=True)
    original = target.read_text()
    target.write_text("user edit")
    with pytest.raises(ValueError, match="用户编辑"):
        sync(tmp_path, [], apply=True)
    assert target.read_text() == "user edit"
    target.write_text(original)
    sync(tmp_path, [], apply=True)
    assert not target.exists()
    bad = {**artifact, "target": "../../elsewhere"}
    with pytest.raises(ValueError):
        sync(tmp_path, [bad], apply=True)
