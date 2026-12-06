"""Opt-in model/CLI integration check, with disposable data and only a local Read tool.

Run from the project root: python tests/manual_model_smoke.py /path/to/model.env /path/to/claude
Uses the existing DeepSeek credential in both API formats. Never runs competition tools.
"""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

import httpx
import uvicorn
from dotenv import dotenv_values

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.app import create_app
from server.model_service import ModelUpdate
from server.settings import Settings


async def main():
    source = dotenv_values(sys.argv[1])
    key = source.get("ANTHROPIC_AUTH_TOKEN") or source.get("ANTHROPIC_API_KEY")
    if not key:
        raise SystemExit("Credential not configured")
    for name in ("CLAUDE_COMMAND", "CLAUDE_PROMPT", "CLAUDE_PROMPT_FILE"):
        os.environ.pop(name, None)
    os.environ["CLAUDE_ALLOWED_TOOLS"] = "Read"
    with tempfile.TemporaryDirectory(prefix="qiming-model-smoke-") as directory:
        root = Path(directory)
        os.environ["CLAUDE_CONFIG_DIR"] = str(root / "runtime")
        settings = Settings(
            _env_file=None,
            mcp_token="smoke-private-mcp-token-123456789012",
            admin_token="smoke-private-admin-token-1234567890",
            console_no_auth=False,
            data_dir=root / "data",
            workspace_dir=root / "workspace",
            public_url="http://127.0.0.1:8898",
            agent_service_url="http://127.0.0.1:8898",
            claude_enabled=True,
            claude_command=sys.argv[2],
        )
        settings.workspace_dir.mkdir()
        (settings.workspace_dir / "check.txt").write_text("QM-CHECK-4817")
        app = create_app(settings)
        server = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=8898, log_level="error", access_log=False)
        )
        running = asyncio.create_task(server.serve())
        while not server.started:
            if running.done():
                await running
            await asyncio.sleep(0.1)
        try:
            async with httpx.AsyncClient(
                base_url=settings.public_url,
                timeout=30,
                headers={"Authorization": "Bearer " + settings.admin_token},
            ) as client:

                async def turn(prompt, previous=None):
                    path = (
                        f"/api/agent/tasks/{previous}/continue" if previous else "/api/agent/tasks"
                    )
                    response = await client.post(path, json={"prompt": prompt, "max_turns": 5})
                    response.raise_for_status()
                    task_id = response.json()["id"]
                    for _ in range(240):
                        task = (await client.get(f"/api/agent/tasks/{task_id}")).json()
                        if task["status"] in {"completed", "failed", "cancelled", "interrupted"}:
                            if task["status"] != "completed":
                                raise RuntimeError(
                                    str(task.get("error", "failed")).replace(key, "[secret]")
                                )
                            return task
                        await asyncio.sleep(0.5)
                    await client.post(f"/api/agent/tasks/{task_id}/cancel")
                    raise RuntimeError("Smoke task timed out")

                for protocol in ("anthropic", "openai"):
                    update = ModelUpdate(
                        protocol=protocol,
                        base_url="https://api.deepseek.com/anthropic"
                        if protocol == "anthropic"
                        else "https://api.deepseek.com/v1",
                        api_key=key,
                        model=source.get("ANTHROPIC_MODEL", ""),
                        context_window=1000000,
                    )
                    model_service = app.state.model_service
                    model_service.persist(model_service.resolve(update))
                    print(json.dumps({"protocol": protocol, "phase": "start"}), flush=True)
                    first = await turn(
                        "仅调用 Read 读取当前目录 check.txt，记住其中的校验词并原样回复。"
                        "不要调用其他工具。"
                    )
                    assert "QM-CHECK-4817" in first["result"]
                    assert first["session_ready"]
                    second = await turn("不要调用工具。只回复刚才读取的校验词。", first["id"])
                    assert "QM-CHECK-4817" in second["result"]
                    compact = await turn("/compact", second["id"])
                    activity = (
                        await client.get(f"/api/agent/tasks/{compact['id']}/activity")
                    ).json()
                    compact_seen = any("压缩完成" in event["text"] for event in activity["items"])
                    last = await turn("不要调用工具，只回复此前记住的校验词。", compact["id"])
                    assert "QM-CHECK-4817" in last["result"]
                    assert compact_seen
                    print(
                        json.dumps(
                            {
                                "protocol": protocol,
                                "read_tool": True,
                                "resume": True,
                                "compact_event": compact_seen,
                                "memory_after_compact": True,
                            }
                        ),
                        flush=True,
                    )
        finally:
            server.should_exit = True
            await running


if __name__ == "__main__":
    asyncio.run(main())
