from pathlib import Path

import httpx
import pytest

from server.app import create_app
from server.settings import Settings


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None,
        mcp_token="test-token-that-is-at-least-32-characters",
        console_no_auth=False,
        data_dir=tmp_path / "data",
        workspace_dir=tmp_path / "workspace",
        web_dir=tmp_path / "web",
        tools_file=Path("config/tools.yaml"),
        output_limit=1024,
    )


@pytest.fixture
async def service(settings):
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
            headers={"Authorization": f"Bearer {settings.mcp_token}"},
        ) as client:
            yield client, app
