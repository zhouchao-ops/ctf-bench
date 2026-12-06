"""Host-only image builder. No candidate scripts run during privileged installation."""

import asyncio
import json
import os
import tempfile
from pathlib import Path

from dotenv import dotenv_values, set_key

from server.dependencies import APT_PACKAGE


def merge_packages(existing, requested):
    import re

    merged = {}
    for item in [*existing, *requested]:
        if not isinstance(item, str) or not re.fullmatch(APT_PACKAGE, item):
            raise ValueError("无效的 APT 包声明")
        name = item.split("=", 1)[0]
        old = merged.get(name)
        if old and "=" in old and "=" in item and old != item:
            raise ValueError(f"依赖版本冲突：{name}")
        merged[name] = old if old and "=" in old else item
    if len(merged) > 200:
        raise ValueError("依赖包数量超过 200")
    return sorted(merged.values())


async def command(argv, *, cwd=None, timeout=1200, log=None):
    process = await asyncio.create_subprocess_exec(
        *argv, cwd=cwd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    tail = bytearray()

    async def read():
        while chunk := await process.stdout.read(8192):
            tail.extend(chunk)
            del tail[:-8000]
            if log:
                log.write(chunk)
                log.flush()

    reader = asyncio.create_task(read())
    try:
        async with asyncio.timeout(timeout):
            await process.wait()
            await reader
        if process.returncode:
            raise RuntimeError(tail.decode(errors="replace")[-3000:])
        return tail.decode().strip()
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()
        reader.cancel()
        await asyncio.gather(reader, return_exceptions=True)


async def runtime_image(project):
    container = await command(["docker", "compose", "ps", "-q", "toolbox"], cwd=project)
    if not container:
        raise RuntimeError("toolbox 服务未运行")
    return await command(["docker", "inspect", "--format", "{{.Image}}", container])


async def install_job(client, job, project):
    project = Path(project).resolve()
    endpoint = f"/api/evolution/worker/toolchains/{job['id']}"
    manifest = project / "config/runtime-packages.json"
    envfile = project / ".env"
    logdir = project / "data/toolchain-logs"
    logdir.mkdir(parents=True, exist_ok=True, mode=0o700)
    old_manifest = manifest.read_bytes()
    previous_image = None
    changed = False
    switched = False

    async def update(state, detail="", drain=False):
        response = await client.post(
            endpoint + ("/drain" if drain else ""),
            json=dict(lease=job["lease"], state=state, detail=detail),
        )
        response.raise_for_status()
        return response.json()

    try:
        packages = merge_packages(json.loads(old_manifest)["apt"], job["apt"])
        previous_image = await runtime_image(project)
        base = "kali-toolbox-base:" + job["id"]
        tag = "kali-toolbox-toolchain:" + job["id"]
        await command(["docker", "tag", previous_image, base])
        with tempfile.TemporaryDirectory(prefix="toolbox-build-") as temp:
            context = Path(temp)
            (context / "packages.json").write_text(json.dumps({"apt": packages}))
            (context / "Dockerfile").write_text(
                f"FROM {base}\nUSER root\nCOPY packages.json /tmp/toolchain-packages.json\n"
                "RUN /usr/bin/python3 /app/scripts/install_toolchain.py "
                "/tmp/toolchain-packages.json\nUSER toolbox\n"
            )
            with (logdir / f"{job['id']}.log").open("ab") as log:
                await command(["docker", "build", "--pull=false", "-t", tag, temp], log=log)
        await update("waiting_idle", "镜像构建完成，等待任务和审核空闲")
        while not (await update("applying", "切换工具链镜像", drain=True))["idle"]:
            await asyncio.sleep(5)
            await update("waiting_idle", "等待执行中的任务和审核完成")
        # Preserve unrelated .env configuration. Persist dependencies for future clean rebuilds.
        pending = manifest.with_suffix(".tmp")
        pending.write_text(json.dumps({"apt": packages}, indent=2) + "\n")
        os.replace(pending, manifest)
        changed = True
        set_key(envfile, "TOOLBOX_IMAGE", tag)
        await command(
            [
                "docker",
                "compose",
                "up",
                "-d",
                "--no-build",
                "--wait",
                "--wait-timeout",
                "120",
                "toolbox",
            ],
            cwd=project,
            timeout=150,
        )
        switched = True
        for attempt in range(20):
            try:
                await update("ready", "原生依赖已安装，待评测候选已恢复")
                return
            except Exception:
                if attempt == 19:
                    raise
                await asyncio.sleep(2)
    except Exception as exc:
        if changed and not switched:
            # Roll back to the exact image that was running, even if its tag changed meanwhile.
            set_key(envfile, "TOOLBOX_IMAGE", previous_image)
            manifest.write_bytes(old_manifest)
            try:
                await command(
                    [
                        "docker",
                        "compose",
                        "up",
                        "-d",
                        "--no-build",
                        "--wait",
                        "--wait-timeout",
                        "120",
                        "toolbox",
                    ],
                    cwd=project,
                    timeout=150,
                )
            except Exception as rollback:
                (logdir / f"{job['id']}.rollback.log").write_text(str(rollback))
        if switched:
            # A lost completion ACK must not roll back a healthy service with new running jobs.
            # On lease recovery the API inspects installed packages and resumes waiting candidates.
            (logdir / f"{job['id']}.ack.log").write_text(str(exc))
        else:
            await update("failed", str(exc)[-3500:])


def load_token(project):
    return os.environ.get("KALI_WORKER_TOKEN") or dotenv_values(Path(project) / ".env").get(
        "KALI_WORKER_TOKEN"
    )
