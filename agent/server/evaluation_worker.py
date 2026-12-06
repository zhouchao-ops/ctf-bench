"""Host-side evaluation worker with optional declarative toolchain management."""

import argparse
import asyncio
import json
import os
import time
from uuid import uuid4

import httpx
from jsonschema import ValidationError

from server.evolution_models import Observation
from server.models import ToolSpec
from server.registry import Registry


class DockerSandbox:
    def __init__(self, image: str):
        self.image = image

    def command(self, name, argv):
        return [
            "docker",
            "run",
            "--rm",
            "-i",
            "--pull=never",
            "--name",
            name,
            "--label",
            "toolbox.role=evaluation",
            "--network=none",
            "--read-only",
            "--cap-drop=ALL",
            "--security-opt=no-new-privileges",
            "--user=1000:1000",
            "--pids-limit=64",
            "--memory=256m",
            "--cpus=1",
            "--init",
            "--tmpfs",
            "/tmp:rw,nosuid,size=32m,uid=1000,gid=1000",
            "--tmpfs",
            "/work:rw,nosuid,size=32m,uid=1000,gid=1000",
            "--workdir=/work",
            "--env",
            "HOME=/work",
            "--env",
            "TMPDIR=/tmp",
            "--env",
            "LANG=C.UTF-8",
            "--entrypoint",
            argv[0],
            self.image,
            *argv[1:],
        ]

    async def run(self, spec: ToolSpec, arguments: dict, timeout: float) -> Observation:
        start = time.monotonic()
        name = "toolbox-eval-" + uuid4().hex
        buffers = [bytearray(), bytearray()]
        truncated = False
        readers = []
        process = None

        async def read(stream, buffer):
            nonlocal truncated
            while chunk := await stream.read(8192):
                remaining = max(0, 65536 - len(buffer))
                buffer.extend(chunk[:remaining])
                truncated |= len(chunk) > remaining

        try:
            values = Registry.arguments(spec, arguments)
            command = self.command(name, Registry.argv(spec, values))
            process = await asyncio.create_subprocess_exec(
                *command,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            readers = [
                asyncio.create_task(read(process.stdout, buffers[0])),
                asyncio.create_task(read(process.stderr, buffers[1])),
            ]
            async with asyncio.timeout(timeout):
                if spec.input_mode == "json_stdin":
                    try:
                        process.stdin.write(json.dumps(values, ensure_ascii=False).encode())
                        await process.stdin.drain()
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                process.stdin.close()
                code = await process.wait()
                await asyncio.gather(*readers)
            return Observation(
                status="error" if code in {125, 126, 127} else "success",
                exit_code=code,
                stdout=buffers[0].decode(errors="replace"),
                stderr=buffers[1].decode(errors="replace"),
                duration_ms=round((time.monotonic() - start) * 1000),
                truncated=truncated,
            )
        except TimeoutError:
            return Observation(
                status="timeout", duration_ms=round((time.monotonic() - start) * 1000)
            )
        except (OSError, ValueError, ValidationError) as exc:
            return Observation(status="error", stderr=str(exc)[:4000])
        finally:
            if process is not None:
                # Kill ONLY the container name generated for this one invocation.
                cleanup = await asyncio.create_subprocess_exec(
                    "docker",
                    "rm",
                    "-f",
                    name,
                    stdout=asyncio.subprocess.DEVNULL,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                try:
                    await asyncio.wait_for(cleanup.wait(), 10)
                except TimeoutError:
                    cleanup.kill()
                    await cleanup.wait()
                if process.returncode is None:
                    process.kill()
                await process.wait()
            for task in readers:
                task.cancel()
            await asyncio.gather(*readers, return_exceptions=True)


async def evaluate_job(job, sandbox, concurrency=2):
    deadline = time.monotonic() + 600
    result = {"lease": job["lease"], "baseline": [], "candidate": [], "environment": sandbox.image}
    slots = asyncio.Semaphore(concurrency)

    async def execute(spec, case):
        async with slots:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return Observation(status="timeout", stderr="评测总时限已耗尽").model_dump()
            output = await sandbox.run(spec, case["arguments"], min(remaining, spec.timeout, 30))
            return output.model_dump()

    for key, content in (("baseline", job["baseline"]), ("candidate", job["content"])):
        if content is None:
            continue
        spec = ToolSpec.model_validate(content)
        result[key] = await asyncio.gather(*(execute(spec, case) for case in job["suite"]["cases"]))
    return result


async def serve(url, token, image, once, concurrency=2, project=None):
    from server.toolchain_worker import command, install_job, runtime_image

    async with httpx.AsyncClient(
        base_url=url, headers={"Authorization": f"Bearer {token}"}, timeout=20
    ) as client:
        while True:
            try:
                if project:
                    response = await client.post("/api/evolution/worker/toolchains/claim")
                    response.raise_for_status()
                    if package_job := response.json():
                        await install_job(client, package_job, project)
                # Resolve on each job so later candidates use newly installed clients.
                immutable = (
                    await runtime_image(project)
                    if project
                    else await command(["docker", "image", "inspect", image, "--format", "{{.Id}}"])
                )
                response = await client.post("/api/evolution/worker/claim")
                response.raise_for_status()
                job = response.json()
                if job:
                    report = await evaluate_job(job, DockerSandbox(immutable), concurrency)
                    result = await client.post(
                        f"/api/evolution/worker/{job['id']}/complete", json=report
                    )
                    result.raise_for_status()
                    print(f"{job['id']}: {result.json()['state']}", flush=True)
            except (httpx.HTTPError, RuntimeError, OSError) as exc:
                # Do not log headers/tokens. Durable leases allow restart recovery.
                print(f"worker.retry: {type(exc).__name__}", flush=True)
                if once:
                    raise
            if once:
                return
            await asyncio.sleep(3)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", default="http://localhost:8765")
    parser.add_argument("--image", default="kali-toolbox-toolbox:latest")
    parser.add_argument("--project", help="Compose 项目目录；启用依赖安装与空闲切换")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--concurrency", type=int, choices=range(1, 9), default=2)
    args = parser.parse_args()
    from server.toolchain_worker import load_token

    token = load_token(args.project) if args.project else os.environ.get("KALI_WORKER_TOKEN")
    if not token:
        parser.error("请通过环境变量设置 KALI_WORKER_TOKEN")
    lock = None
    if args.project:
        import fcntl
        from pathlib import Path

        directory = Path(args.project) / "data"
        directory.mkdir(exist_ok=True)
        lock = (directory / "worker.lock").open("w")
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("此项目已有 Worker 正在运行")
    asyncio.run(serve(args.url, token, args.image, args.once, args.concurrency, args.project))


if __name__ == "__main__":
    main()
