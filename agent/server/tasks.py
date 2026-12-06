"""按任务隔离运行环境。

每个任务（一个 Agent / 一个调用方）有自己的状态目录，作为它所有工具调用的
HOME 与 TMPDIR：john 的 pot、sqlmap 的会话、pwntools 与 radare2 的缓存因此
互不可见，不会互相污染。任务标识来自请求头 X-Task-Id（缺失或非法时归入
default），目录按 TTL 回收。
"""

import hashlib
import json
import re
import shutil
import threading
import time
from contextvars import ContextVar
from pathlib import Path
from uuid import uuid4

from starlette.datastructures import Headers

from server.models import CallContext, ToolSpec

HEADER = "x-task-id"
DEFAULT = "default"
NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
SWEEP_INTERVAL = 60

TASK: ContextVar[str] = ContextVar("task", default=DEFAULT)
TRACE: ContextVar[CallContext | None] = ContextVar("trace", default=None)


def context_task(context: CallContext) -> str:
    # Session + task + agent scope; transport headers are not an identity/permission boundary.
    data = [context.session_id, context.task_id, context.agent_id]
    return "ctx-" + hashlib.sha256(json.dumps(data).encode()).hexdigest()[:32]


def normalize(raw: str | None) -> str:
    """归一化任务标识；非法值（含未展开的占位符）一律归入 default。"""
    name = (raw or "").strip().lower()
    return name if NAME.fullmatch(name) else DEFAULT


def current() -> str:
    return TASK.get()


class TaskScope:
    """把请求头里的任务标识放进 ContextVar，供执行器读取。"""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        token = TASK.set(normalize(Headers(scope=scope).get(HEADER)))
        try:
            return await self.app(scope, receive, send)
        finally:
            TASK.reset(token)


class Tasks:
    """任务状态目录：<root>/<任务名>，以及过期回收。"""

    def __init__(self, root: Path, ttl: int):
        self.root, self.ttl = root.resolve(), ttl
        self.swept = 0.0
        self.leases: dict[str, int] = {}
        self.guard = threading.Lock()

    def home(self, name: str) -> Path:
        if normalize(name) != name:
            raise ValueError("无效任务标识")
        path = self.root / name
        if path.is_symlink():
            raise ValueError("任务目录不能是符号链接")
        if any(
            (path / name).is_symlink() for name in ("tmp", "work", "versions.json", "versions.tmp")
        ):
            raise ValueError("任务状态路径不能是符号链接")
        (path / "tmp").mkdir(parents=True, exist_ok=True, mode=0o700)
        # 用目录 mtime 记录活跃时间，回收时据此判断是否过期。
        path.touch()
        return path

    def acquire(self, name: str):
        with self.guard:
            self.leases[name] = self.leases.get(name, 0) + 1

    def relinquish(self, name: str):
        with self.guard:
            self.leases[name] -= 1
            if not self.leases[name]:
                del self.leases[name]

    def pinned(self, name: str, spec: ToolSpec) -> ToolSpec:
        home = self.home(name)
        path = home / "versions.json"
        versions = json.loads(path.read_text()) if path.exists() else {}
        if spec.name not in versions:
            versions[spec.name] = spec.model_dump()
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps(versions, ensure_ascii=False))
            temp.replace(path)
        return ToolSpec.model_validate(versions[spec.name])

    def sweep(self, force: bool = False) -> list[str]:
        now = time.monotonic()
        if not force and now - self.swept < SWEEP_INTERVAL:
            return []
        self.swept = now
        if not self.root.exists():
            return []
        deadline = time.time() - self.ttl
        removed = []
        for path in self.root.iterdir():
            if path.name.startswith(".trash-") and not path.is_symlink():
                shutil.rmtree(path, ignore_errors=True)
                continue
            with self.guard:
                if (
                    not path.is_dir()
                    or path.is_symlink()
                    or path.name in self.leases
                    or path.stat().st_mtime >= deadline
                ):
                    continue
                trash = self.root / (".trash-" + uuid4().hex)
                path.rename(trash)
            # Bulk deletion is performed by the background maintenance thread, outside the guard.
            shutil.rmtree(trash, ignore_errors=True)
            removed.append(path.name)
        return removed

    def release(self, name: str) -> bool:
        with self.guard:
            if normalize(name) != name or name in self.leases:
                raise ValueError("任务无效或仍有调用等待/执行")
            path = self.root / name
            if path.is_symlink():
                raise ValueError("任务目录不能是符号链接")
            if not path.is_dir():
                return False
            trash = self.root / (".trash-" + uuid4().hex)
            path.rename(trash)
        shutil.rmtree(trash, ignore_errors=True)
        return True

    def listing(self, active: dict[str, int]) -> list[dict]:
        if not self.root.exists():
            return []
        items = []
        for path in sorted(self.root.iterdir()):
            if path.name.startswith(".") or not path.is_dir() or path.is_symlink():
                continue
            try:
                last_used = int(path.stat().st_mtime)
            except FileNotFoundError:
                continue
            items.append(
                {
                    "id": path.name,
                    "home": str(path),
                    "last_used": last_used,
                    "active": active.get(path.name, 0),
                    "ttl": self.ttl,
                }
            )
        return items
