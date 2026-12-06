"""任务隔离：状态目录按任务分开、运行记录可归属、目录可按需或按 TTL 回收。"""

import asyncio
import os
import sys
import time

import pytest

from server.tasks import Tasks, normalize

pytestmark = pytest.mark.anyio


def env_tool(name="where_am_i"):
    """把 HOME 打印出来，并在 HOME 里留一个标记文件。"""
    code = (
        "import os, pathlib; home = os.environ['HOME']; print(home); "
        "pathlib.Path(home, 'marker').write_text(home)"
    )
    return {
        "name": name,
        "title": "任务环境",
        "description": "test",
        "group": "测试",
        "command": sys.executable,
        "args": ["-c", code],
        "input_schema": {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        },
        "timeout": 10,
    }


def slow_tool(name="slow_task_tool"):
    return {**env_tool(name), "args": ["-c", "import time; time.sleep(30)"], "timeout": 60}


async def test_normalize_rejects_bad_names():
    assert normalize("agent-a") == "agent-a"
    assert normalize("Agent-A") == "agent-a"
    assert normalize(" a_b-1 ") == "a_b-1"
    # 非法值一律归入 default：路径穿越、空格、未展开的变量占位符都不能落到目录名上
    for raw in (None, "", "../../etc", "a b", "-x", "${KALI_TASK_ID}", "x" * 65):
        assert normalize(raw) == "default", raw


async def test_each_task_gets_its_own_home(service):
    client, app = service
    await client.post("/api/tools", json=env_tool())

    homes = {}
    for task in ("agent-a", "agent-b"):
        result = await client.post(
            "/api/tools/where_am_i/run", json={"arguments": {}}, headers={"X-Task-Id": task}
        )
        homes[task] = result.json()["stdout"].strip()

    assert homes["agent-a"] != homes["agent-b"]
    for task, home in homes.items():
        assert os.path.basename(home) == task
        assert os.path.exists(os.path.join(home, "marker"))


async def test_invalid_task_header_uses_default_home(service):
    client, _ = service
    await client.post("/api/tools", json=env_tool())
    result = await client.post(
        "/api/tools/where_am_i/run", json={"arguments": {}}, headers={"X-Task-Id": "../escape"}
    )
    home = result.json()["stdout"].strip()
    assert home.endswith(os.path.join("tasks", "default"))


async def test_runs_are_attributed_and_filterable(service):
    client, _ = service
    await client.post("/api/tools", json=env_tool())
    await client.post(
        "/api/tools/where_am_i/run", json={"arguments": {}}, headers={"X-Task-Id": "agent-a"}
    )

    mine = (await client.get("/api/runs", params={"task": "agent-a"})).json()
    assert mine["items"][0]["task"] == "agent-a"
    assert (await client.get("/api/runs", params={"task": "agent-b"})).json()["total"] == 0


async def test_list_and_release_task(service):
    client, app = service
    await client.post("/api/tools", json=env_tool())
    await client.post(
        "/api/tools/where_am_i/run", json={"arguments": {}}, headers={"X-Task-Id": "agent-a"}
    )

    listed = (await client.get("/api/tasks")).json()
    entry = next(item for item in listed if item["id"] == "agent-a")
    assert entry["active"] == 0
    assert os.path.isdir(entry["home"])

    released = (await client.delete("/api/tasks/agent-a")).json()
    assert released == {"id": "agent-a", "released": True}
    assert not os.path.exists(entry["home"])
    assert (await client.delete("/api/tasks/agent-a")).json()["released"] is False


async def test_release_refused_while_running(service):
    client, app = service
    await client.post("/api/tools", json=slow_tool())

    request = asyncio.create_task(
        client.post(
            "/api/tools/slow_task_tool/run", json={"arguments": {}}, headers={"X-Task-Id": "busy"}
        )
    )
    await asyncio.sleep(0.3)
    assert app.state.bridge.runner.by_task == {"busy": 1}
    assert (await client.delete("/api/tasks/busy")).status_code == 409

    request.cancel()
    await asyncio.gather(request, return_exceptions=True)
    await asyncio.sleep(0.1)
    assert app.state.bridge.runner.by_task == {}


async def test_sweep_reclaims_only_stale_dirs(tmp_path):
    tasks = Tasks(tmp_path / "tasks", ttl=3600)
    fresh = tasks.home("fresh")
    stale = tasks.home("stale")
    old = time.time() - 7200
    os.utime(stale, (old, old))

    removed = tasks.sweep(force=True)
    assert removed == ["stale"]
    assert fresh.is_dir() and not stale.exists()
