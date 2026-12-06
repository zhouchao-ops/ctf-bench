"""Disposable UI test server. Cannot access the production data directory."""

import os
import sys
import tempfile
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.app import create_app
from server.settings import Settings

if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="toolbox-ui-test-") as directory:
        root = Path(directory)
        port = int(os.environ.get("QIMING_TEST_PORT", "8891"))
        settings = Settings(
            _env_file=None,
            mcp_token="ui-agent-test-token-1234567890",
            admin_token="ui-admin-test-token-1234567890",
            worker_token="ui-worker-test-token-1234567890",
            data_dir=root / "data",
            workspace_dir=root / "workspace",
            web_dir=Path("web/dist"),
            tools_file=Path("config/tools.yaml"),
            public_url=f"http://localhost:{port}",
            agent_service_url=f"http://127.0.0.1:{port}",
        )
        if os.environ.get("QIMING_LIVE_TEST") == "1":
            import shutil

            if not (os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get("ANTHROPIC_API_KEY")):
                raise SystemExit("Load the provider environment before a live integration run")
            settings.claude_enabled = True
            settings.claude_command = shutil.which("claude") or "claude"
            os.environ["CLAUDE_CONFIG_DIR"] = str(root / "runtime-config")
        if (
            os.environ.get("TOOLBOX_UI_CLAUDE_TEST") == "1"
            or os.environ.get("QIMING_UI_TEST") == "1"
        ):
            from server.claude_tasks import ClaudeTasks

            fake = root / "claude"
            fixture = (
                "fake_agent.py"
                if os.environ.get("QIMING_UI_TEST") == "1"
                else "fake_claude_terminal.py"
            )
            fake.write_text(
                "#!" + sys.executable + "\n" + Path("tests/fixtures", fixture).read_text()
            )
            fake.chmod(0o755)
            settings.claude_enabled = True
            settings.claude_command = str(fake)
            os.environ["ANTHROPIC_API_KEY"] = "mock-ui-key"
            os.environ["ANTHROPIC_MODEL"] = "test-model"
            os.environ["CLAUDE_COMMAND"] = str(fake)

            async def ready(self):
                return

            ClaudeTasks.wait_ready = ready
        uvicorn.run(create_app(settings), host="127.0.0.1", port=port)
