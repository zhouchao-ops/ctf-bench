import asyncio

import httpx
import pytest

from server.app import create_app
from server.claude_skills import ClaudeSkills

pytestmark = pytest.mark.anyio


@pytest.fixture
async def skills_service(settings, tmp_path, monkeypatch):
    settings.claude_enabled = True
    settings.claude_skills_dir = tmp_path / "bundled"
    settings.admin_token = "skill-admin-token-123456789012345"
    root = settings.claude_skills_dir / "sample"
    root.mkdir(parents=True)
    (root / "SKILL.md").write_text("---\nname: sample\ndescription: 示例方法\n---\n正文")
    (root / "references").mkdir()
    (root / "references/usage.md").write_text("参考内容")
    config = tmp_path / "config"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(config))
    monkeypatch.delenv("CLAUDE_PROMPT", raising=False)
    monkeypatch.delenv("CLAUDE_PROMPT_FILE", raising=False)
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
            headers={"Authorization": f"Bearer {settings.admin_token}"},
        ) as client:
            yield client, app, config


async def test_skill_install_details_toggle_and_restart(skills_service):
    client, app, config = skills_service
    manager = app.state.claude_skills
    listing = (await client.get("/api/claude/skills")).json()
    assert listing["available"] and listing["items"][0]["enabled"]
    link = config / "skills/sample"
    assert (link / "SKILL.md").read_text().endswith("正文")
    detail = (await client.get("/api/claude/skills/sample")).json()
    assert detail["files"] == ["SKILL.md", "references/usage.md"]
    file = await client.get(
        "/api/claude/skills/sample/file", params={"path": "references/usage.md"}
    )
    assert file.json()["content"] == "参考内容"
    response = await client.put("/api/claude/skills/sample/enabled", json={"enabled": False})
    assert response.status_code == 200 and not link.exists()
    # Simulate the config tmpfs being recreated on container restart.
    (config / "skills").unlink()
    recovered = ClaudeSkills(manager.store, manager.settings, asyncio.Lock())
    await recovered.open()
    assert not (await recovered.items())[0]["enabled"] and not link.exists()
    await client.put("/api/claude/skills/sample/enabled", json={"enabled": True})
    assert (link / "references/usage.md").read_text() == "参考内容"


async def test_skill_files_are_confined_and_require_admin(skills_service, tmp_path):
    client, app, _ = skills_service
    manager = app.state.claude_skills
    outside = tmp_path / "private.txt"
    outside.write_text("private")
    (manager.source / "sample/leak.txt").symlink_to(outside)
    for path in ["../../private.txt", str(outside), "leak.txt"]:
        assert (
            await client.get("/api/claude/skills/sample/file", params={"path": path})
        ).status_code == 404
    headers = {"Authorization": f"Bearer {manager.settings.mcp_token}"}
    assert (await client.get("/api/claude/skills", headers=headers)).status_code == 401
    assert (
        await client.put(
            "/api/claude/skills/sample/enabled", headers=headers, json={"enabled": False}
        )
    ).status_code == 401
    assert (await client.get("/api/claude/skills/missing")).status_code == 404
    (manager.source / "sample/large.txt").write_bytes(b"x" * 1_000_001)
    assert (
        await client.get("/api/claude/skills/sample/file", params={"path": "large.txt"})
    ).status_code == 413


async def test_invalid_skill_is_not_activated(skills_service):
    client, app, _ = skills_service
    root = app.state.claude_skills.source / "broken"
    root.mkdir()
    (root / "SKILL.md").write_text("---\nname: [broken\n---\n")
    items = (await client.get("/api/claude/skills")).json()["items"]
    item = next(x for x in items if x["id"] == "broken")
    assert item["error"] and not item["enabled"]
    response = await client.put("/api/claude/skills/broken/enabled", json={"enabled": True})
    assert response.status_code == 422


async def test_normal_image_does_not_install_or_toggle(service):
    client, app = service
    assert not (await client.get("/api/claude/skills")).json()["available"]
    assert not app.state.claude_skills.directory.exists()
    assert (
        await client.put("/api/claude/skills/toolbox-evolve/enabled", json={"enabled": False})
    ).status_code == 409
