import httpx
import pytest
from fastmcp import Client

from server.app import create_app

pytestmark = pytest.mark.anyio

# Synthetic records live only in disposable test databases.
BODY = {
    "cve_id": "CVE-2099-90001",
    "title": "测试产品权限校验问题",
    "description": "仅用于测试的记录，覆盖中文关键词检索。",
    "products": ["Example Widget", "测试产品"],
    "affected_versions": "示例版本范围",
    "severity": "high",
    "cvss_score": 7.5,
    "published_date": "2099-01-01",
    "remediation": "示例修复建议",
    "references": ["https://example.com/advisory"],
    "tags": ["权限校验"],
}


async def test_empty_library_and_read_only_tools_exist_before_content_is_added(service):
    client, app = service
    response = (await client.get("/api/cves")).json()
    assert response["total"] == 0 and response["items"] == []
    async with Client(app.state.bridge.server) as mcp:
        names = {t.name for t in await mcp.list_tools()}
        assert {"cve_search", "cve_get"} <= names
        assert not any(name in names for name in ["cve_create", "cve_delete", "cve_import"])
        result = await mcp.call_tool("cve_search", {})
        assert result.structured_content["items"] == []
    assert (await client.get("/api/cves/CVE-2099-90001")).status_code == 404


async def test_crud_normalization_and_mcp_detail(service):
    client, app = service
    created = await client.post("/api/cves", json={**BODY, "cve_id": " cve-2099-90001 "})
    assert created.status_code == 201
    record = created.json()
    assert record["cve_id"] == BODY["cve_id"]
    assert (await client.post("/api/cves", json=BODY)).status_code == 409
    updated = await client.put("/api/cves/cve-2099-90001", json={**BODY, "title": "修订后的标题"})
    assert updated.json()["created_at"] == record["created_at"]
    assert (await client.put("/api/cves/CVE-2099-90002", json=BODY)).status_code == 422
    async with Client(app.state.bridge.server) as mcp:
        found = await mcp.call_tool("cve_search", {"query": "cve-2099-90001"})
        assert found.structured_content["items"][0]["title"] == "修订后的标题"
        detail = await mcp.call_tool("cve_get", {"cve_id": "cve-2099-90001"})
        assert detail.structured_content["remediation"] == BODY["remediation"]
        assert detail.structured_content["references"] == BODY["references"]
    assert (await client.delete("/api/cves/CVE-2099-90001")).status_code == 200
    assert (await client.get("/api/cves")).json()["total"] == 0
    assert (await client.delete("/api/cves/CVE-2099-90001")).status_code == 404


async def test_search_filters_pagination_and_literal_wildcards(service):
    client, _ = service
    await client.post("/api/cves", json=BODY)
    await client.post("/api/cves", json={**BODY, "cve_id": "CVE-2099-90002", "severity": "low"})
    await client.post("/api/cves", json={**BODY, "cve_id": "CVE-2099-90003", "products": ["Other"]})
    result = (
        await client.get(
            "/api/cves", params={"query": "权限 中文", "product": "widget", "severity": "high"}
        )
    ).json()
    assert result["total"] == 1 and result["items"][0]["cve_id"] == BODY["cve_id"]
    first = (await client.get("/api/cves", params={"limit": 1})).json()
    second = (await client.get("/api/cves", params={"limit": 1, "offset": 1})).json()
    assert first["total"] == 3 and first["items"][0]["cve_id"] != second["items"][0]["cve_id"]
    for query in ["%", "_", "' OR 1=1 --"]:
        assert (await client.get("/api/cves", params={"query": query})).json()["total"] == 0
    assert (await client.get("/api/cves", params={"query": "权限校验"})).json()["total"] == 3
    assert (await client.get("/api/cves", params={"limit": 51})).status_code == 422


async def test_import_validation_duplicate_policy_and_atomicity(service):
    client, _ = service
    await client.post("/api/cves", json=BODY)
    other = {**BODY, "cve_id": "CVE-2099-90002"}
    result = await client.post(
        "/api/cves/import", json={"records": [{**BODY, "title": "覆盖"}, other]}
    )
    assert result.json() == {"created": 1, "updated": 0, "skipped": 1}
    assert (await client.get("/api/cves/CVE-2099-90001")).json()["title"] == BODY["title"]
    result = await client.post(
        "/api/cves/import", json={"records": [{**BODY, "title": "覆盖"}], "mode": "replace"}
    )
    assert result.json() == {"created": 0, "updated": 1, "skipped": 0}
    assert (await client.get("/api/cves/CVE-2099-90001")).json()["title"] == "覆盖"
    fresh = {**BODY, "cve_id": "CVE-2099-90003"}
    for batch in [[fresh, {**other, "cvss_score": 11}], [fresh, fresh]]:
        assert (await client.post("/api/cves/import", json={"records": batch})).status_code == 422
        assert (await client.get("/api/cves/CVE-2099-90003")).status_code == 404


@pytest.mark.parametrize(
    "values",
    [
        {"cve_id": "wrong"},
        {"title": "   "},
        {"references": ["javascript:alert(1)"]},
        {"severity": "urgent"},
        {"cvss_score": -1},
        {"published_date": "not-a-date"},
    ],
)
async def test_invalid_records_are_not_written(service, values):
    client, _ = service
    assert (await client.post("/api/cves", json={**BODY, **values})).status_code == 422
    assert (await client.get("/api/cves")).json()["total"] == 0


async def test_cve_records_persist_and_management_requires_admin(settings):
    settings.admin_token = "separate-admin-token-for-cve-tests"
    for iteration in range(2):
        app = create_app(settings)
        async with app.router.lifespan_context(app):
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://testserver"
            ) as client:
                agent = {"Authorization": f"Bearer {settings.mcp_token}"}
                admin = {"Authorization": f"Bearer {settings.admin_token}"}
                assert (await client.get("/api/cves", headers=agent)).status_code == 401
                assert (await client.post("/api/cves", headers=agent, json=BODY)).status_code == 401
                if iteration == 0:
                    assert (
                        await client.post("/api/cves", headers=admin, json=BODY)
                    ).status_code == 201
                else:
                    assert (await client.get("/api/cves", headers=admin)).json()["total"] == 1
