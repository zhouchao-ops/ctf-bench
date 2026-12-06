import io
import json
import sys
import time
from unittest.mock import AsyncMock

import pytest
from pydantic import ValidationError

from server.dependencies import Dependencies
from server.models import ToolSpec
from server.toolchain_worker import install_job, merge_packages
from server.toolchains import Update
from tools.db_client import invocation, redis_input


@pytest.mark.parametrize("package", ["--help", "pkg;id", "https://x/pkg.deb", "$(id)", "../x"])
def test_packages_are_data(package):
    with pytest.raises(ValidationError):
        Dependencies(apt=[package])


def test_merge_keeps_pins_and_rejects_conflicts():
    assert merge_packages(["redis-tools=1.0"], ["redis-tools", "jq"]) == ["jq", "redis-tools=1.0"]
    with pytest.raises(ValueError):
        merge_packages(["jq=1"], ["jq=2"])


def test_existing_revisions_unchanged():
    spec = ToolSpec(name="demo", title="Demo", description="demo", command="echo")
    assert "dependencies" not in spec.model_dump()
    assert "input_mode" not in spec.model_dump()


def test_native_database_clients(monkeypatch):
    monkeypatch.setattr("tools.db_client.shutil.which", lambda name: "/usr/bin/" + name)
    args, payload, env = invocation({"command": "select 1;", "password": "secret"})
    assert args[0] == "/usr/bin/mariadb"
    assert args[1] == "--no-defaults"
    assert "--port=3306" in args
    assert "secret" not in " ".join(args) and env["MYSQL_PWD"] == "secret"
    assert payload == "select 1;\n"
    args, payload, env = invocation(
        {
            "scheme": "redis",
            "password": "secret",
            "command": 'SELECT 1; SET key "hello; world"; GET key',
        }
    )
    assert args[0] == "/usr/bin/redis-cli" and "6379" in args
    assert "--user" not in args and "-e" in args
    assert env["REDISCLI_AUTH"] == "secret" and "secret" not in args
    assert payload == '"SELECT" "1"\n"SET" "key" "hello; world"\n"GET" "key"\n'
    assert redis_input('SET k "中文"\nGET k') == '"SET" "k" "中文"\n"GET" "k"\n'
    with pytest.raises(ValueError):
        invocation({"scheme": "redis", "port": "99999", "command": "PING"})
    with pytest.raises(ValueError):
        redis_input('SET key "unterminated')


@pytest.mark.parametrize(
    "output,code",
    [
        ('"ERR ordinary value"\n', 0),
        ('error:"ERR bad command"\n', 1),
        ('["OK",error:"WRONGTYPE"]\n', 1),
        ('"中文; data"\n', 0),
    ],
)
def test_redis_stdin_errors_are_not_success(monkeypatch, output, code, capsys):
    from tools import db_client

    monkeypatch.setattr(db_client.sys, "stdin", io.StringIO("{}"))
    monkeypatch.setattr(
        db_client,
        "invocation",
        lambda _: (
            [
                sys.executable,
                "-c",
                f"import sys; sys.stdin.read(); print({output!r}, end='')",
                "--json",
            ],
            "PING\n",
            {},
        ),
    )
    assert db_client.main() == code
    captured = capsys.readouterr()
    assert bool(captured.err) == bool(code)


@pytest.mark.anyio
async def test_dependency_queue_dedup_drain_and_resume(service, monkeypatch):
    client, app = service
    installed = {}
    monkeypatch.setattr("server.dependencies.installed_packages", lambda: installed)
    spec = dict(
        name="native_demo",
        title="Native",
        description="native",
        command="echo",
        dependencies={"apt": ["redis-tools"]},
    )
    result = await client.post(
        "/api/evolution/proposals",
        json=dict(target="native_demo", title="Native", reason="reuse", content=spec),
    )
    assert result.status_code == 201
    id = result.json()["id"]
    assert (
        await client.put(
            "/api/evolution/suites/native_demo",
            json={
                "target": "native_demo",
                "cases": [
                    {"id": "one", "arguments": {}, "stdout_equals": "\n"},
                    {"id": "two", "arguments": {}, "stdout_equals": "\n"},
                ],
            },
        )
    ).status_code == 200
    evolution = app.state.evolution
    item = await evolution.evaluate(id)
    assert item["state"] == "waiting_dependencies" and item["attempts"] == 0
    service = evolution.toolchains
    duplicate = await service.request(Dependencies(apt=["redis-tools"]))
    assert duplicate["id"] == item["toolchain_job"]
    job = await service.claim()
    assert await service.claim() is None
    service.runner.pending = 1
    update = Update(lease=job["lease"], state="applying")
    assert not (await service.update(job["id"], update, drain=True))["idle"]
    service.runner.pending = 0
    assert (await service.update(job["id"], update, drain=True))["idle"]
    assert evolution.upgrade_until > time.monotonic()
    assert (
        await client.post("/api/tools/native_demo/run", json={"arguments": {}})
    ).status_code == 503
    installed["redis-tools"] = "8.0"
    await service.update(job["id"], Update(lease=job["lease"], state="ready"))
    # Retrying after a lost completion response is idempotent, never triggers rollback.
    await service.update(job["id"], Update(lease=job["lease"], state="ready"))
    assert (await evolution.get("proposal", id))["state"] == "queued"
    assert evolution.upgrade_until == 0
    assert (await evolution.claim())["id"] == id
    # Admin/MCP token cannot impersonate installation worker.
    assert (await client.post("/api/evolution/worker/toolchains/claim")).status_code == 401


@pytest.mark.anyio
async def test_new_target_context_and_json_stdin(service):
    client, app = service
    context = await app.state.evolution.context("not_created")
    assert context["tool"] is None
    assert "dependencies" in context["tool_schema"]["properties"]
    result = await client.post(
        "/api/tools",
        json=dict(
            name="stdin_demo",
            title="stdin",
            description="stdin",
            command=sys.executable,
            args=[
                "-c",
                "import json,sys; print(json.load(sys.stdin)['text']); print(len(sys.argv))",
            ],
            input_mode="json_stdin",
            input_schema={
                "type": "object",
                "properties": {"text": {"type": "string", "default": "default-value"}},
                "additionalProperties": False,
            },
        ),
    )
    assert result.status_code == 201
    result = await client.post("/api/tools/stdin_demo/run", json={"arguments": {}})
    assert result.json()["stdout"] == "default-value\n1\n"


@pytest.mark.anyio
async def test_worker_rolls_back_after_switch_failure(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    manifest = tmp_path / "config/runtime-packages.json"
    manifest.write_text('{"apt": ["jq"]}')
    (tmp_path / ".env").write_text("KALI_WORKER_TOKEN=kept\n")
    calls = []

    async def command(argv, **kwargs):
        calls.append(argv)
        if "up" in argv and sum("up" in call for call in calls) == 1:
            raise RuntimeError("healthcheck failed")
        return "ok"

    monkeypatch.setattr("server.toolchain_worker.command", command)
    monkeypatch.setattr(
        "server.toolchain_worker.runtime_image", AsyncMock(return_value="sha256:old")
    )
    response = type(
        "Response", (), {"raise_for_status": lambda _: None, "json": lambda _: {"idle": True}}
    )()
    client = type("Client", (), {"post": AsyncMock(return_value=response)})()
    await install_job(client, {"id": "fixture", "lease": "lease", "apt": ["redis-tools"]}, tmp_path)
    assert json.loads(manifest.read_text()) == {"apt": ["jq"]}
    assert "sha256:old" in (tmp_path / ".env").read_text()
    assert "KALI_WORKER_TOKEN=kept" in (tmp_path / ".env").read_text()
    assert client.post.call_args.kwargs["json"]["state"] == "failed"
