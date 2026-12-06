import json
import stat

import httpx
import pytest

from server.model_service import ModelConfig, ModelService, ModelUpdate, parse_env

pytestmark = pytest.mark.anyio


async def test_settings_secret_lifecycle_and_provider_isolation(service, monkeypatch):
    client, app = service
    manager = app.state.model_service
    body = {"model": "test-model", "api_key": "never-echo-this"}
    response = await client.put("/api/model-service/config", json=body)
    assert response.status_code == 200 and response.json()["ready"]
    assert "never-echo-this" not in response.text and "api_key" not in response.json()
    assert stat.S_IMODE(manager.path.stat().st_mode) == 0o600
    assert json.loads(manager.path.read_text())["api_key"] == "never-echo-this"
    body.pop("api_key")
    assert (await client.put("/api/model-service/config", json=body)).json()["has_api_key"]
    changed = manager.resolve(ModelUpdate(**body, base_url="https://different.invalid/v1"))
    assert not changed.api_key.get_secret_value()
    cleared = await client.put("/api/model-service/config", json={**body, "clear_api_key": True})
    assert not cleared.json()["ready"]
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "old-env-secret")
    restarted = ModelService(manager.settings)
    await restarted.open()
    try:
        assert not restarted.ready and not restarted.config.api_key.get_secret_value()
    finally:
        await restarted.close()


async def test_environment_import_is_literal_private_and_model_remains_selectable(service):
    client, app = service
    source = (
        'export ANTHROPIC_BASE_URL="https://api.deepseek.com/anthropic"\n'
        'export ANTHROPIC_AUTH_TOKEN="import-secret"\n'
        'export ANTHROPIC_MODEL="deepseek-model[1m]"'
    )
    parsed = await client.post("/api/model-service/import", json={"env_text": source})
    assert parsed.status_code == 200 and parsed.json()["has_imported_key"]
    assert "import-secret" not in parsed.text
    fields = parsed.json()["fields"]
    fields["model"] = "other-model"
    saved = await client.put("/api/model-service/config", json={**fields, "env_text": source})
    assert saved.json()["model"] == "other-model" and saved.json()["ready"]
    assert app.state.model_service.config.api_key.get_secret_value() == "import-secret"
    for bad in [
        "export ANTHROPIC_API_KEY=$(cat /secret)",
        'eval "secret"',
        "ANTHROPIC_API_KEY=`id`",
        "ANTHROPIC_API_KEY=x; curl bad",
        "OPENAI_API_KEY=x\nANTHROPIC_MODEL=m",
    ]:
        response = await client.post("/api/model-service/import", json={"env_text": bad})
        assert response.status_code == 422 and bad not in response.text
    invalid = await client.put(
        "/api/model-service/config",
        json={"api_key": "do-not-reflect-secret", "context_window": "do-not-reflect-secret"},
    )
    assert invalid.status_code == 422 and "do-not-reflect-secret" not in invalid.text


async def test_first_boot_migration_and_child_environment(settings, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_AUTH_TOKEN", "private-provider-secret")
    monkeypatch.setenv("ANTHROPIC_MODEL", "deepseek-model[1m]")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://api.deepseek.com/anthropic")
    service = ModelService(settings)
    await service.open()
    try:
        assert service.config.model == "deepseek-model"
        assert service.config.context_window == 1000000
        token = service.register()
        env = service.runtime_env(token)
        assert "private-provider-secret" not in json.dumps(env)
        assert env["ANTHROPIC_API_KEY"] == token
        assert env["CLAUDE_CODE_AUTO_COMPACT_WINDOW"] == "128000"
        assert env["CLAUDE_AUTOCOMPACT_PCT_OVERRIDE"] == "70"
        service.persist(ModelConfig(model="new-model", api_key="replacement"))
        assert service.sessions[token].model == "deepseek-model"
    finally:
        await service.close()


@pytest.mark.parametrize(
    "protocol,resource", [("anthropic", "/v1/messages"), ("openai", "/v1/chat/completions")]
)
async def test_connection_and_model_discovery(service, protocol, resource):
    client, app = service
    models = app.state.model_service
    calls = []

    def handle(request):
        calls.append(request)
        assert request.headers["authorization"] == "Bearer probe-key"
        if request.method == "GET":
            return httpx.Response(200, json={"data": [{"id": "a"}, {"id": "b"}]})
        assert request.url.path == resource
        return httpx.Response(
            200,
            json={"content": [{"type": "text", "text": "OK"}]}
            if protocol == "anthropic"
            else {"choices": [{"message": {"content": "OK"}}]},
        )

    await models.client.aclose()
    models.client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    body = {
        "protocol": protocol,
        "base_url": "https://provider.invalid",
        "api_key": "probe-key",
        "model": "a",
    }
    assert (await client.post("/api/model-service/models", json=body)).json()["models"] == [
        "a",
        "b",
    ]
    assert (await client.post("/api/model-service/test", json=body)).json()["ok"]
    assert not models.path.exists()  # A check must not overwrite the saved settings.


async def test_probe_error_never_echoes_upstream_credentials(service):
    client, app = service
    service = app.state.model_service
    await service.client.aclose()
    service.client = httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(401, text="your key is leaked-secret")
        )
    )
    result = await client.post(
        "/api/model-service/test", json={"model": "a", "api_key": "leaked-secret"}
    )
    assert result.status_code == 502 and "leaked-secret" not in result.text


async def test_blank_or_unknown_assignments_are_rejected():
    for source in ["", "export FOO=x", "ANTHROPIC_API_KEY=$TOKEN"]:
        with pytest.raises(ValueError):
            parse_env(source)
