import json
import os
import subprocess
from pathlib import Path

import pytest

from server import claude_tasks as entry

ROOT = Path(__file__).resolve().parents[1]


def test_prompt_env_and_file_are_literal(tmp_path):
    env = {
        "ANTHROPIC_API_KEY": "test-key",
        "KALI_MCP_TOKEN": "test-token",
        "CLAUDE_WORKDIR": str(tmp_path),
        "CLAUDE_PROMPT": '测试 $(touch /tmp/no) "quote"\nnext',
    }
    prompt = entry.prompt_from_env(env)
    assert prompt == env["CLAUDE_PROMPT"]
    path = tmp_path / "prompt.txt"
    path.write_text(prompt)
    env.pop("CLAUDE_PROMPT")
    env["CLAUDE_PROMPT_FILE"] = str(path)
    assert entry.prompt_from_env(env) == prompt
    args, _ = entry.command(env, tmp_path / "mcp.json", {"model": "custom-model", "max_turns": 50})
    assert args[args.index("--model") + 1] == "custom-model"
    assert "test-key" not in args and prompt not in args
    assert "--bare" in args and "--strict-mcp-config" in args
    env["CLAUDE_PROMPT"] = "conflict"
    with pytest.raises(ValueError, match="只能配置一个"):
        entry.prompt_from_env(env)


def test_build_scripts_forward_arguments_without_shell_expansion(tmp_path):
    log = tmp_path / "calls.jsonl"
    fake = tmp_path / "docker"
    fake.write_text(
        "#!/usr/bin/env python3\nimport json,os,sys\n"
        'with open(os.environ["BUILD_TEST_LOG"],"a") as f:\n'
        ' f.write(json.dumps(sys.argv[1:])+"\\n")\n'
    )
    fake.chmod(0o755)
    env = {
        **os.environ,
        "PATH": str(tmp_path) + os.pathsep + os.environ["PATH"],
        "BUILD_TEST_LOG": str(log),
        "EXTRA_PACKAGES": "jq curl",
        "BUILD_MCP_BASE": "1",
        "MCP_BASE_IMAGE": "local/base:test",
        "CLAUDE_CODE_VERSION": "2.1.285",
    }
    result = subprocess.run(
        [str(ROOT / "scripts/build-claude.sh"), "local/claude:test", "--platform", "linux/arm64"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    assert len(calls) == 2
    assert calls[0][-1] == str(ROOT) and "EXTRA_PACKAGES=jq curl" in calls[0]
    assert "local/base:test" in calls[0] and "MCP_BASE_IMAGE=local/base:test" in calls[1]
    assert all("linux/arm64" in args for args in calls)
    assert "ANTHROPIC_API_KEY" not in log.read_text()
