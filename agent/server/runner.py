import asyncio
import json
import logging
import os
import shutil
import signal
import time
from contextlib import AsyncExitStack
from contextvars import ContextVar
from uuid import uuid4

from fastapi import HTTPException

from server.dependencies import missing
from server.models import CallContext, RunResult
from server.output import Capture, read_output
from server.registry import Registry, digest
from server.settings import Settings
from server.store import Store
from server.tasks import TASK, TRACE, Tasks, context_task, current

RUN_ID: ContextVar[str] = ContextVar("run_id")
logger = logging.getLogger(__name__)


class Runner:
    def __init__(self, registry: Registry, store: Store, settings: Settings, tasks: Tasks):
        self.registry, self.store, self.settings, self.tasks = registry, store, settings, tasks
        self.semaphore = asyncio.Semaphore(settings.concurrency)
        self.active = 0
        self.by_task: dict[str, int] = {}
        self.locks: dict[str, asyncio.Lock] = {}
        self.pending = 0
        self.on_failure = None
        self.jobs: dict[str, asyncio.Task] = {}
        self.closing = False
        self.upgrade_until = 0.0
        self.stdbuf = shutil.which("stdbuf")

    async def submit(self, name, arguments, source="panel", parent_id=None, context=None):
        if time.monotonic() < self.upgrade_until:
            raise HTTPException(503, "工具链正在切换，请稍后重试", headers={"Retry-After": "5"})
        if self.closing:
            raise HTTPException(503, "服务正在关闭")
        if self.pending >= self.settings.concurrency + self.settings.queue_limit:
            raise HTTPException(429, "执行队列已满，请稍后重试", headers={"Retry-After": "1"})
        self.pending += 1
        task_token = TASK.set(context_task(context)) if context else None
        trace_token = TRACE.set(context) if context else None
        task_id = current()
        self.tasks.acquire(task_id)
        try:
            spec = self.registry.get(name)
            if not spec.enabled:
                raise ValueError("工具已停用")
            if task_id != "default":
                spec = self.tasks.pinned(task_id, spec)
            absent = missing(spec.dependencies)
            if absent:
                raise ValueError("依赖尚未就绪：" + ", ".join(absent))
            values = self.registry.arguments(spec, arguments)
            self.registry.argv(spec, values)
            # Fail before accepting the job if its workspace cannot be created.
            self.tasks.home(task_id)
            id = uuid4().hex
            persist = asyncio.create_task(
                self.store.start(
                    id,
                    name,
                    "tool",
                    source,
                    values,
                    parent_id,
                    task_id,
                    revision=digest(spec.model_dump()),
                    trace=TRACE.get().model_dump() if TRACE.get() else {},
                    status="queued",
                )
            )
            try:
                await asyncio.shield(persist)
            except asyncio.CancelledError:
                await persist
                result = RunResult(id=id, status="cancelled", duration_ms=0)
                await self.store.finish(id, result.status, 0, result.model_dump())
                raise
            job = asyncio.create_task(self._launch(id, spec, values, source, parent_id, task_id))
            self.jobs[id] = job
            job.add_done_callback(lambda task: self._done(id, task, task_id))
            return id
        except BaseException:
            self.pending -= 1
            self.tasks.relinquish(task_id)
            raise
        finally:
            if trace_token is not None:
                TRACE.reset(trace_token)
            if task_token is not None:
                TASK.reset(task_token)

    def _done(self, id, job, task_id):
        self.jobs.pop(id, None)
        self.pending -= 1
        self.tasks.relinquish(task_id)
        if not job.cancelled() and job.exception():
            logger.error("Background execution %s failed: %s", id, type(job.exception()).__name__)

    async def _launch(self, id, spec, values, source, parent_id, task_id):
        token = RUN_ID.set(id)
        try:
            async with AsyncExitStack() as stack:
                for key in sorted(set(spec.resource_locks)):
                    await stack.enter_async_context(self.locks.setdefault(key, asyncio.Lock()))
                return await self._execute(spec, values, source, parent_id)
        except BaseException as exc:
            row = await self.store.run(id)
            if row and row["status"] in {"queued", "running"}:
                result = RunResult.model_validate(row["result"])
                result.status = "cancelled" if isinstance(exc, asyncio.CancelledError) else "failed"
                if result.status == "failed":
                    result.stderr += f"\n执行器异常：{type(exc).__name__}"
                await self.store.finish(id, result.status, result.duration_ms, result.model_dump())
            raise
        finally:
            RUN_ID.reset(token)

    async def run(
        self, name, arguments, source="panel", parent_id=None, context: CallContext | None = None
    ) -> RunResult:
        id = await self.submit(name, arguments, source, parent_id, context)
        try:
            return await self.jobs[id]
        except asyncio.CancelledError:
            await self._cancel_unstarted(id)
            raise

    async def _cancel_unstarted(self, id):
        result = await self.status(id)
        if result.status == "queued":
            result.status = "cancelled"
            await self.store.finish(id, result.status, result.duration_ms, result.model_dump())

    async def call(self, name, arguments, context=None):
        """Short MCP wait; the owned job continues after client timeout/disconnection."""
        id = await self.submit(name, arguments, source="mcp", context=context)
        job = self.jobs[id]
        if self.settings.mcp_wait_seconds:
            try:
                return await asyncio.wait_for(asyncio.shield(job), self.settings.mcp_wait_seconds)
            except TimeoutError:
                pass
        return await self.status(id)

    async def status(self, id):
        row = await self.store.run(id)
        if row is None:
            raise HTTPException(404, "执行记录不存在或已过保留期")
        body = row["result"] or {}
        return RunResult.model_validate(
            {**body, "id": id, "status": row["status"], "duration_ms": row["duration_ms"] or 0}
        )

    async def output(self, id, stream="stdout", offset=0, limit=16384):
        if stream not in {"stdout", "stderr"} or offset < 0 or not 4 <= limit <= 65536:
            raise ValueError("输出读取参数无效")
        result = await self.status(id)
        final = result.status not in {"queued", "running"}
        chunk = await asyncio.to_thread(
            read_output,
            self.store.logs_dir,
            id,
            stream,
            offset,
            limit,
            final,
            getattr(result, stream),
        )
        return {
            "id": id,
            "status": result.status,
            "stream": stream,
            "offset": offset,
            "output_truncated": result.output_truncated,
            **chunk,
        }

    async def cancel(self, id):
        await self.status(id)
        job = self.jobs.get(id)
        if job and not job.done() and not job.cancelling():
            job.cancel()
        if job:
            await asyncio.gather(asyncio.shield(job), return_exceptions=True)
            await self._cancel_unstarted(id)
        return await self.status(id)

    async def close(self):
        self.closing = True
        ids = list(self.jobs)
        jobs = list(self.jobs.values())
        for job in jobs:
            if not job.cancelling():
                job.cancel()
        await asyncio.gather(*jobs, return_exceptions=True)
        for id in ids:
            await self._cancel_unstarted(id)

    async def _execute(self, spec, arguments: dict, source, parent_id) -> RunResult:
        task_id, id = current(), RUN_ID.get()
        home = self.tasks.home(task_id)
        cwd = self.settings.workspace_dir.resolve()
        if spec.workspace_mode == "task":
            cwd = home / "work"
            cwd.mkdir(exist_ok=True)
        async with self.semaphore:
            self.active += 1
            self.by_task[task_id] = self.by_task.get(task_id, 0) + 1
            start = time.monotonic()
            process = None
            readers = []
            publisher = None
            capture = Capture(
                self.store.logs_dir, id, self.settings.output_limit, self.settings.log_limit
            )
            status, exit_code = "failed", None

            def snapshot(state="running"):
                return capture.result(state, round((time.monotonic() - start) * 1000), exit_code)

            async def publish():
                while True:
                    await asyncio.sleep(0.25)
                    if capture.dirty:
                        capture.dirty = False
                        result = snapshot()
                        await self.store.progress(id, result.model_dump())

            async def kill_group(sig):
                if process is not None:
                    try:
                        os.killpg(process.pid, sig)
                    except ProcessLookupError:
                        pass

            async def terminate():
                # Grace period lets cooperative tools flush their own buffers.
                await kill_group(signal.SIGTERM)
                if process:
                    try:
                        await asyncio.wait_for(asyncio.shield(process.wait()), 0.5)
                    except TimeoutError:
                        pass
                await kill_group(signal.SIGKILL)

            try:
                await capture.open()
                await self.store.progress(id, snapshot().model_dump())
                publisher = asyncio.create_task(publish())
                argv = self.registry.argv(spec, arguments)
                if self.stdbuf:
                    argv = [self.stdbuf, "-oL", "-eL", *argv]
                process = await asyncio.create_subprocess_exec(
                    *argv,
                    stdin=asyncio.subprocess.PIPE if spec.input_mode == "json_stdin" else None,
                    cwd=cwd,
                    env={
                        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                        "HOME": str(home),
                        "TMPDIR": str(home / "tmp"),
                        "TOOLBOX_INPUT_DIR": str(self.settings.workspace_dir.resolve()),
                        "PYTHONUNBUFFERED": "1",
                        "LANG": "C.UTF-8",
                    },
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    start_new_session=True,
                )
                readers = [
                    asyncio.create_task(capture.read(0, process.stdout)),
                    asyncio.create_task(capture.read(1, process.stderr)),
                ]
                # Shield readers from the timeout cancellation: drain them AFTER stopping children.
                async with asyncio.timeout(spec.timeout):
                    if spec.input_mode == "json_stdin":
                        try:
                            process.stdin.write(json.dumps(arguments, ensure_ascii=False).encode())
                            await process.stdin.drain()
                        except (BrokenPipeError, ConnectionResetError):
                            pass
                        finally:
                            process.stdin.close()
                    exit_code = await process.wait()
                    await kill_group(signal.SIGKILL)
                    await asyncio.shield(asyncio.gather(*readers))
                status = "success" if exit_code == 0 else "failed"
            except TimeoutError:
                status = "timeout"
                await terminate()
            except asyncio.CancelledError:
                status = "cancelled"
                await terminate()
                raise
            except (OSError, ValueError) as exc:
                if len(capture.files) == 2:
                    await capture.append(1, str(exc).encode()[: self.settings.output_limit])
                else:
                    capture.buffers[1].extend(str(exc).encode()[: self.settings.output_limit])
            finally:
                await kill_group(signal.SIGKILL)
                if process:
                    try:
                        await asyncio.wait_for(process.wait(), 2)
                    except TimeoutError:
                        capture.incomplete = True
                    exit_code = process.returncode
                if readers:
                    done, pending = await asyncio.wait(readers, timeout=2)
                    for reader in pending:
                        reader.cancel()
                    results = await asyncio.gather(*readers, return_exceptions=True)
                    if pending or any(isinstance(value, BaseException) for value in results):
                        # Be explicit about any incomplete capture; never silently discard it.
                        capture.incomplete = True
                if publisher:
                    publisher.cancel()
                    await asyncio.gather(publisher, return_exceptions=True)
                await capture.close()
                self.active -= 1
                self.by_task[task_id] -= 1
                if not self.by_task[task_id]:
                    del self.by_task[task_id]
                result = snapshot(status)
                await self.store.finish(id, status, result.duration_ms, result.model_dump())
            if self.on_failure and result.status in {"failed", "timeout"}:
                await self.on_failure(spec.name, task_id, TRACE.get(), result)
            return result
