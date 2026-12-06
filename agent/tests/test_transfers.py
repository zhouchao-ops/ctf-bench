import httpx
import pytest
from fastmcp import Client

from server.app import create_app
from server.registry import digest

pytestmark = pytest.mark.anyio

TOOL = {"name": "transfer_echo", "title": "导入测试", "description": "测试工具", "command": "echo"}
EXP = {"title": "判断思路", "problem": "场景", "solution": "思路", "evidence": ["测试依据"]}
CVE = {"cve_id": "CVE-2099-80001", "title": "测试资料"}
SUITE = {
    "target": "transfer_echo",
    "cases": [
        {"id": "one", "stdout_contains": "ok"},
        {"id": "two", "stdout_equals": "ok"},
    ],
}


def bundle(module, records):
    return {"format": "kali-toolbox", "version": 1, "module": module, "records": records}


async def apply(client, data, mode="skip"):
    body = {"bundle": data, "mode": mode}
    preview = await client.post("/api/transfers/preview", json=body)
    assert preview.status_code == 200, preview.text
    response = await client.post(
        "/api/transfers/import",
        json={
            **body,
            "expected_state": preview.json()["state"],
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


async def test_roundtrip_all_modules_and_repeat_import(service):
    client, app = service
    assert (await apply(client, bundle("tools", [TOOL])))["created"] == 1
    async with Client(app.state.bridge.server) as mcp:
        assert TOOL["name"] in {tool.name for tool in await mcp.list_tools()}
    await client.post(
        "/api/toolsets", json={"id": "transfer_set", "name": "测试", "tools": [TOOL["name"]]}
    )
    exp = (await client.post("/api/experiences", json=EXP)).json()
    await client.post("/api/cves", json=CVE)
    await client.put("/api/evolution/suites/transfer_echo", json=SUITE)
    for module in ["tools", "toolsets", "experiences", "cves", "suites"]:
        exported = await client.get(f"/api/transfers/{module}/export")
        assert exported.status_code == 200
        assert "attachment" in exported.headers["content-disposition"]
        data = exported.json()
        assert data["module"] == module and data["version"] == 1 and data["records"]
        preview = (await client.post("/api/transfers/preview", json={"bundle": data})).json()
        assert preview["skipped"] == len(data["records"])
        result = await apply(client, data)
        assert result["created"] == result["updated"] == 0
        if module == "experiences":
            assert data["records"][0]["id"] == exp["id"]
            assert "status" not in data["records"][0] and "review" not in data["records"][0]
        if module == "tools":
            assert all("revision" not in r and "available" not in r for r in data["records"])
    suites = await app.state.evolution.store.entities("suite")
    exported = (await client.get("/api/transfers/suites/export")).json()
    await apply(client, exported, "replace")
    assert (await app.state.evolution.store.entities("suite"))[0]["revision"] == suites[0][
        "revision"
    ]


async def test_experience_replace_resets_approval_and_preserves_before_audit(service):
    client, app = service
    item = (await client.post("/api/experiences", json=EXP)).json()
    await client.post(f"/api/experiences/{item['id']}/verified", json={"note": "测试通过"})
    data = (await client.get("/api/transfers/experiences/export")).json()
    data["records"][0]["solution"] = "修订思路"
    await apply(client, data, "replace")
    result = (await client.get("/api/experiences")).json()[0]
    assert result["status"] == "pending" and result["solution"] == "修订思路"
    assert result["content_revision"] != item["content_revision"]
    assert not (await client.get("/api/experiences/search", params={"q": "修订"})).json()
    audits = await app.state.evolution.store.entities("experience_review")
    assert audits[-1]["before"]["status"] == "verified" and audits[-1]["source"] == "import"
    # A file cannot grant approval to its own records.
    data["records"][0]["status"] = "verified"
    assert (await client.post("/api/transfers/preview", json={"bundle": data})).status_code == 422


async def test_stale_preview_and_changed_options_rejected(service):
    client, _ = service
    data = bundle("cves", [CVE])
    body = {"bundle": data, "mode": "replace"}
    preview = (await client.post("/api/transfers/preview", json=body)).json()
    await client.post("/api/cves", json={**CVE, "title": "其他修改"})
    response = await client.post(
        "/api/transfers/import", json={**body, "expected_state": preview["state"]}
    )
    assert response.status_code == 409
    assert (await client.get(f"/api/cves/{CVE['cve_id']}")).json()["title"] == "其他修改"
    preview = (await client.post("/api/transfers/preview", json=body)).json()
    assert (
        await client.post(
            "/api/transfers/import",
            json={
                **body,
                "mode": "skip",
                "expected_state": preview["state"],
            },
        )
    ).status_code == 409
    assert (await apply(client, data, "replace"))["updated"] == 1


@pytest.mark.parametrize(
    "data",
    [
        bundle("tools", [TOOL, {**TOOL, "name": "cve_get"}]),
        bundle("tools", [TOOL, {**TOOL, "name": "bad", "script": "def broken("}]),
        bundle("cves", [CVE, {**CVE, "cve_id": "invalid"}]),
        bundle("cves", [CVE, {**CVE, "cve_id": CVE["cve_id"].lower()}]),
        bundle("experiences", [{**EXP, "id": "a" * 32, "expires_at": "2026-01-01"}]),
        bundle("toolsets", [{"id": "test", "name": "test", "tools": ["nonexistent_tool"]}]),
        {**bundle("tools", [TOOL]), "version": 2},
    ],
)
async def test_invalid_batch_does_not_partially_write(service, data):
    client, _ = service
    before = (await client.get("/api/transfers/tools/export")).json()["records"]
    for route in ["preview", "import"]:
        response = await client.post(f"/api/transfers/{route}", json={"bundle": data})
        assert response.status_code == 422, response.text
    assert (await client.get("/api/transfers/tools/export")).json()["records"] == before
    assert (await client.get("/api/cves")).json()["total"] == 0


async def test_tools_replacement_preserves_others_and_versions(service):
    client, app = service
    await apply(client, bundle("tools", [TOOL]))
    before = len(app.state.bridge.runner.registry.tools)
    data = bundle("tools", [{**TOOL, "title": "修改后的标题", "enabled": False}])
    await apply(client, data, "replace")
    registry = app.state.bridge.runner.registry
    assert len(registry.tools) == before and not registry.get(TOOL["name"]).enabled
    assert len(registry.history(TOOL["name"])) == 2
    async with Client(app.state.bridge.server) as mcp:
        assert TOOL["name"] not in {tool.name for tool in await mcp.list_tools()}
    assert digest(registry.get(TOOL["name"]).model_dump()) in {
        item["revision"] for item in registry.history(TOOL["name"])
    }


async def test_import_requires_preview_and_admin_and_rejects_oversize(settings, monkeypatch):
    import server.transfers as transfers

    settings.admin_token = "admin-transfer-token"
    settings.worker_token = "worker-transfer-token"
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            for token in [None, settings.mcp_token, settings.worker_token]:
                headers = {"Authorization": f"Bearer {token}"} if token else {}
                for path in ["/api/transfers/modules", "/api/transfers/tools/export"]:
                    assert (await client.get(path, headers=headers)).status_code == 401
                assert (
                    await client.post("/api/transfers/import", headers=headers, json={})
                ).status_code == 401
            client.headers["Authorization"] = f"Bearer {settings.admin_token}"
            assert (
                await client.post("/api/transfers/import", json={"bundle": bundle("tools", [])})
            ).status_code == 409
            monkeypatch.setattr(transfers, "MAX_BYTES", 100)
            assert (
                await client.post("/api/transfers/preview", content=" " * 101)
            ).status_code == 413
            assert (
                await client.post("/api/transfers/preview", content="invalid json")
            ).status_code == 422


async def test_large_cve_library_exports_and_can_be_previewed(service):
    client, app = service
    from server.cves import CveInput
    from server.store import utcnow

    entries = []
    for number in range(5001):
        item = CveInput(cve_id=f"CVE-2099-{10000 + number}", title="批量测试").model_dump(
            mode="json"
        )
        item.update(id=item["cve_id"], created_at=utcnow(), updated_at=utcnow())
        entries.append(("cve", item))
    await app.state.cves.store.save_entities(entries)
    exported = await client.get("/api/transfers/cves/export")
    assert exported.status_code == 200
    data = exported.json()
    assert len(data["records"]) == 5001
    preview = await client.post("/api/transfers/preview", json={"bundle": data})
    assert preview.status_code == 200 and preview.json()["skipped"] == 5001
