"""Persistent, single-worker Claude Code jobs for the optional Claude image."""

import asyncio
import json
import os
import re
import secrets
import shlex
import shutil
import signal
import tempfile
import time
from pathlib import Path
from typing import Literal
from uuid import uuid4

import anyio
import httpx
from fastapi import APIRouter, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from pydantic import Field

from server.agent_events import ActivityWriter
from server.agent_log import RollingLog
from server.claude_pty import PtyProcess
from server.evolution_models import StrictModel
from server.store import utcnow

TERMINAL = {"completed", "failed", "cancelled", "interrupted"}


def group_sessions(tasks):
    """Collapse a parent_id chain into one session entry.

    A follow-up instruction is stored as a new task so each turn keeps its own
    logs, but the task list should present the whole conversation as one
    session.  Return the latest task of each chain plus ``root_id`` and
    ``turn_count``; the latest task is the one the UI opens and continues.
    """
    by_id = {
        str(task.get("id")): task for task in tasks if task.get("id") is not None
    }

    def root_of(task):
        seen = set()
        current = task
        while True:
            current_id = str(current.get("id"))
            parent_id = current.get("parent_id")
            if not parent_id or str(parent_id) not in by_id or current_id in seen:
                return str(current.get("id"))
            seen.add(current_id)
            current = by_id[str(parent_id)]

    groups = {}
    for task in tasks:
        groups.setdefault(root_of(task), []).append(task)

    sessions = []
    for root_id, items in groups.items():
        latest = max(items, key=lambda item: item.get("created_at") or "")
        session = dict(latest)
        session["root_id"] = root_id
        session["turn_count"] = len(items)
        sessions.append(session)
    sessions.sort(key=lambda item: item.get("created_at") or "", reverse=True)
    return sessions


class TaskInput(StrictModel):
    title: str = Field(default="", max_length=120)
    prompt: str = Field(min_length=1, max_length=1_000_000)
    model: str = Field(default="", max_length=200)
    launch_command: str = Field(default="", max_length=8000)
    max_turns: int = Field(default=0, ge=0)
    mode: Literal["terminal", "batch"] = "terminal"


def prompt_from_env(env):
    prompt, filename = env.get("CLAUDE_PROMPT", ""), env.get("CLAUDE_PROMPT_FILE", "")
    if prompt and filename:
        raise ValueError("CLAUDE_PROMPT 与 CLAUDE_PROMPT_FILE 只能配置一个")
    if filename:
        path = Path(filename)
        if path.stat().st_size > 1_000_000:
            raise ValueError("Prompt 文件不能超过 1 MB")
        prompt = path.read_text()
    return prompt


def launch_parts(value, executable="claude"):
    words = shlex.split(value.replace("\\\n", "")) if value.strip() else [executable, "--bare"]
    env = {}
    while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
        name, content = words.pop(0).split("=", 1)
        env[name] = content
    if not words:
        raise ValueError("启动命令缺少可执行程序")
    managed = {
        "--mcp-config",
        "--output-format",
        "--input-format",
        "--max-turns",
        "--model",
        "--session-id",
        "--resume",
        "-r",
        "--continue",
        "-c",
        "--fork-session",
        "--no-session-persistence",
    }
    if any(word.split("=", 1)[0] in managed for word in words[1:]):
        raise ValueError("MCP、输出格式、模型和轮数由任务配置管理")
    return words, env


def command(env, config, task, executable="claude"):
    args, overrides = launch_parts(task.get("launch_command", ""), executable)
    args += [
        "-p",
        "--output-format",
        "stream-json",
        "--verbose",
        "--include-partial-messages",
        "--strict-mcp-config",
        "--mcp-config",
        str(config),
        "--permission-mode",
        "dontAsk",
    ]
    if task.get("session_id"):
        args += ["--session-id", task["session_id"]]
    if task.get("resume_session_id"):
        args += ["--resume", task["resume_session_id"], "--fork-session"]
    if task["max_turns"] > 0:
        args.extend(["--max-turns", str(task["max_turns"])])
    if not any(x.split("=", 1)[0] in {"--allowedTools", "--allowed-tools"} for x in args):
        args += [
            "--allowedTools",
            env.get(
                "CLAUDE_ALLOWED_TOOLS", "Read,Write,Edit,Glob,Grep,Bash,Skill,mcp__kali-toolbox__*"
            ),
        ]
    if task["model"]:
        args.extend(["--model", task["model"]])
    return args, overrides


def terminal_command(env, config, task, executable="claude"):
    args, overrides = launch_parts(task.get("launch_command", "") or executable, executable)
    forbidden = {"-p", "--print", "--no-session-persistence", "--include-partial-messages"}
    if any(x.split("=", 1)[0] in forbidden for x in args[1:]):
        raise ValueError("交互终端不能使用非交互输出参数")
    args.extend(["--strict-mcp-config", "--mcp-config", str(config)])
    if not any(x.split("=", 1)[0] in {"--allowedTools", "--allowed-tools"} for x in args):
        args.extend(
            [
                "--allowedTools",
                env.get(
                    "CLAUDE_ALLOWED_TOOLS",
                    "Read,Write,Edit,Glob,Grep,Bash,Skill,mcp__kali-toolbox__*",
                ),
            ]
        )
    if task["model"]:
        args.extend(["--model", task["model"]])
    return args, overrides


def readable_output(raw):
    lines = []
    result = None
    for line in raw.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            lines.append(line)
            continue
        if not isinstance(item, dict):
            lines.append(line)
            continue
        if item.get("type") in {"assistant", "user"}:
            for block in item.get("message", {}).get("content", []):
                if not isinstance(block, dict):
                    continue
                if block.get("type") == "text":
                    lines.append(block.get("text", ""))
                elif block.get("type") == "tool_use":
                    lines.append(
                        "调用 "
                        + block.get("name", "")
                        + "\n"
                        + json.dumps(block.get("input", {}), ensure_ascii=False)
                    )
                elif block.get("type") == "tool_result":
                    content = block.get("content", "")
                    lines.append(
                        content
                        if isinstance(content, str)
                        else json.dumps(content, ensure_ascii=False)
                    )
        elif item.get("type") == "result":
            result = item
            lines.append(str(item.get("result") or "\n".join(item.get("errors", []))))
    return "\n\n".join(lines), result


class ClaudeTasks:
    def __init__(self, store, settings, lock, models=None):
        self.store, self.settings, self.lock = store, settings, lock
        self.models = models
        self.directory = settings.data_dir / "claude-tasks"
        self.worker = None
        self.process = None
        self.active_id = None
        self.stopping = False
        self.startup_error = None
        self.pty = None

    def info(self):
        available = self.settings.claude_enabled and bool(
            shutil.which(self.settings.claude_command)
        )
        return {
            "available": available,
            "configured": self.models.ready
            if self.models
            else bool(
                os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")
            ),
            "model": self.models.config.model
            if self.models
            else os.environ.get("ANTHROPIC_MODEL", ""),
            "max_turns": 0,
            "startup_error": self.startup_error,
            "launch_command": os.environ.get("CLAUDE_COMMAND", "claude"),
        }

    async def open(self):
        if not self.settings.claude_enabled:
            return
        self.directory.mkdir(parents=True, exist_ok=True)
        async with self.lock:
            for task in await self.store.entities("claude_task"):
                if task["status"] == "running":
                    task.update(
                        status="interrupted", finished_at=utcnow(), error="服务重启，任务已中断"
                    )
                    await self.store.save_entity("claude_task", task)
        try:
            prompt = prompt_from_env(os.environ)
            if prompt.strip():
                await self.create(
                    TaskInput(
                        title="启动任务",
                        prompt=prompt,
                        model=os.environ.get("ANTHROPIC_MODEL", ""),
                        max_turns=0,
                    ),
                    source="startup",
                )
        except (ValueError, OSError, HTTPException) as exc:
            self.startup_error = str(exc.detail) if isinstance(exc, HTTPException) else str(exc)
        self.worker = asyncio.create_task(self.loop())

    async def get(self, id):
        cursor = await self.store.db.execute(
            "SELECT body FROM entities WHERE kind='claude_task' AND id=?", (id,)
        )
        row = await cursor.fetchone()
        if not row:
            raise HTTPException(404, "任务不存在")
        return json.loads(row[0])

    async def create(self, body, source="manual", previous=None):
        info = self.info()
        if not info["available"]:
            raise HTTPException(503, "当前镜像未启用 Claude Code")
        if not info["configured"]:
            raise HTTPException(503, "请在设置 → 模型服务中填写 API Key 并选择模型")
        if not body.prompt.strip():
            raise ValueError("Prompt 不能为空")
        launch = body.launch_command.strip() or os.environ.get("CLAUDE_COMMAND", "")
        launch_parts(launch, self.settings.claude_command)
        if body.mode == "terminal":
            if body.max_turns:
                raise ValueError("交互终端不限轮数，请将 max_turns 设为 0")
            if len(body.prompt.encode()) > 65536:
                raise ValueError("交互终端的初始 Prompt 不能超过 64 KB")
            terminal_command({}, Path("mcp.json"), {**body.model_dump(), "launch_command": launch})
        async with self.lock:
            items = await self.store.entities("claude_task")
            if previous:
                previous = await self.get(previous["id"])
                if previous["status"] not in TERMINAL or self.active_id == previous["id"]:
                    raise HTTPException(409, "请等待当前任务结束后继续对话")
                if any(
                    x.get("parent_id") == previous["id"] and x["status"] not in TERMINAL
                    for x in items
                ):
                    raise HTTPException(409, "该对话已有后续任务，请等待完成")
            if sum(x["status"] not in TERMINAL for x in items) >= 100:
                raise HTTPException(429, "任务队列已满")
            task = {
                **body.model_dump(),
                "id": uuid4().hex,
                "status": "queued",
                "source": source,
                "title": body.title.strip() or body.prompt.strip().splitlines()[0][:80],
                "model": body.model.strip() or info["model"],
                "launch_command": launch,
                "created_at": utcnow(),
                "started_at": None,
                "finished_at": None,
                "exit_code": None,
                "result": "",
                "error": None,
                "output_bytes": 0,
                "terminal_cols": 120,
                "terminal_rows": 32,
                "session_id": str(uuid4()) if body.mode == "batch" else None,
                "session_ready": False,
                "parent_id": previous["id"] if previous else None,
                "resume_session_id": previous.get("session_id")
                if previous and previous.get("session_ready")
                else None,
                "provider_fingerprint": self.models.fingerprint(body.model.strip() or info["model"])
                if self.models
                else None,
            }
            if (
                previous
                and previous.get("provider_fingerprint")
                and previous["provider_fingerprint"] != task["provider_fingerprint"]
            ):
                task["resume_session_id"] = None
            if previous and not task["resume_session_id"] and previous.get("started_at"):
                # A pre-upgrade job has no native transcript. One bounded handoff creates
                # a persistent session; every subsequent turn uses native resume.
                task["prompt"] = (
                    "历史任务摘要（旧会话迁移）：\n"
                    + previous["prompt"][-8000:]
                    + "\n最近结果：\n"
                    + previous.get("result", "")[-8000:]
                    + "\n当前用户指令：\n"
                    + body.prompt
                )
                task["context_migrated"] = True
            await self.store.save_entity("claude_task", task)
            return task

    def prepare_model_env(self, env, task):
        if not self.models:
            return None
        for name in list(env):
            if name.startswith(("ANTHROPIC_", "OPENAI_")) or name in {
                "DISABLE_AUTO_COMPACT",
                "DISABLE_COMPACT",
                "CLAUDE_CODE_DISABLE_AUTO_COMPACT",
                "CLAUDE_CODE_USE_BEDROCK",
                "CLAUDE_CODE_USE_VERTEX",
                "CLAUDE_CODE_USE_FOUNDRY",
                "CLAUDE_CODE_OAUTH_TOKEN",
            }:
                env.pop(name, None)
        token = self.models.register(task.get("model", ""))
        env.update(self.models.runtime_env(token))
        root = (self.settings.data_dir / "claude-config").resolve()
        root.mkdir(parents=True, exist_ok=True)
        env["CLAUDE_CONFIG_DIR"] = str(root)
        return token

    async def delete(self, id):
        async with self.lock:
            task = await self.get(id)
            if task["status"] not in TERMINAL:
                raise HTTPException(409, "任务尚未结束，不能删除")
            items = await self.store.entities("claude_task")
            if any(item.get("parent_id") == id for item in items):
                raise HTTPException(409, "该任务还有后续轮次，请先删除后续任务")
            await self.store.delete_entity("claude_task", id)
            for suffix in (".log", ".activity", ".terminal"):
                path = self.directory / (id + suffix)
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
            if self.active_id == id:
                self.active_id = None
            return {"id": id, "deleted": True}

    async def cancel(self, id):
        async with self.lock:
            task = await self.get(id)
            if task["status"] in TERMINAL:
                raise HTTPException(409, "任务已结束")
            task.update(status="cancelled", finished_at=utcnow())
            await self.store.save_entity("claude_task", task)
            process = self.process if self.active_id == id else None
        await self.terminate(process)
        return task

    async def terminate(self, process):
        if not process:
            return
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        deadline = time.monotonic() + 5
        while process.returncode is None and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        if process.returncode is None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass

    async def wait_ready(self):
        async with httpx.AsyncClient(trust_env=False, timeout=2) as client:
            for _ in range(120):
                try:
                    url = self.settings.agent_service_url.rstrip("/") + "/health"
                    if (await client.get(url)).status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(0.5)
        raise RuntimeError("MCP 服务未就绪")

    def tail(self, id):
        path = self.directory / (id + ".log")
        if not path.exists():
            return "", False, None
        with path.open("rb") as file:
            size = path.stat().st_size
            file.seek(max(0, size - 262144))
            raw = file.read().decode(errors="replace")
        output, result = readable_output(raw)
        return output, size > 262144, result

    async def loop(self):
        while not self.stopping:
            async with self.lock:
                tasks = sorted(
                    await self.store.entities("claude_task"), key=lambda x: x["created_at"]
                )
                task = next((x for x in tasks if x["status"] == "queued"), None)
                if task and self.info()["configured"] and self.info()["available"]:
                    task.update(status="running", started_at=utcnow())
                    await self.store.save_entity("claude_task", task)
                    self.active_id = task["id"]
                else:
                    task = None
            if task:
                await self.run(task)
                self.active_id = self.process = None
            else:
                await asyncio.sleep(0.2)

    async def run(self, task):
        if task.get("mode") == "terminal":
            await self.run_terminal(task)
            return
        error, code, total = None, None, 0
        model_token, session_ready = None, False
        result_event = None
        activity = ActivityWriter(self.directory / (task["id"] + ".activity"))
        activity.emit("reading", "status", "正在读取任务，准备执行环境")
        try:
            await self.wait_ready()
            with tempfile.TemporaryDirectory(prefix="toolbox-claude-") as directory:
                config = Path(directory) / "mcp.json"
                config.write_text(
                    json.dumps(
                        {
                            "mcpServers": {
                                "kali-toolbox": {
                                    "type": "http",
                                    "url": self.settings.agent_service_url.rstrip("/") + "/mcp",
                                    "headers": {
                                        "Authorization": "Bearer ${KALI_MCP_TOKEN}",
                                    },
                                }
                            }
                        }
                    )
                )
                env = {
                    k: v
                    for k, v in os.environ.items()
                    if k
                    not in {
                        "KALI_ADMIN_TOKEN",
                        "KALI_WORKER_TOKEN",
                        "CLAUDE_PROMPT",
                        "CLAUDE_PROMPT_FILE",
                    }
                }
                args, overrides = command(env, config, task, self.settings.claude_command)
                skills = (self.settings.data_dir / "claude-skills").resolve()
                if (skills / ".claude/skills").is_dir():
                    args.extend(["--add-dir", str(skills)])
                env.update(overrides)
                model_token = self.prepare_model_env(env, task)
                env["KALI_MCP_TOKEN"] = self.settings.mcp_token
                workdir = Path(env.get("CLAUDE_WORKDIR", str(self.settings.workspace_dir)))
                workdir.mkdir(parents=True, exist_ok=True)
                with tempfile.TemporaryFile() as source:
                    source.write(task["prompt"].encode())
                    source.seek(0)
                    async with self.lock:
                        if (await self.get(task["id"]))["status"] != "running":
                            return
                        self.process = await asyncio.create_subprocess_exec(
                            *args,
                            cwd=workdir,
                            env=env,
                            stdin=source,
                            stdout=asyncio.subprocess.PIPE,
                            stderr=asyncio.subprocess.STDOUT,
                            start_new_session=True,
                        )
                pending = b""
                had_delta = False
                with (
                    RollingLog(
                        self.directory / (task["id"] + ".log"), self.settings.log_limit
                    ) as log,
                    (self.directory / (task["id"] + ".terminal")).open("wb") as terminal,
                ):
                    while chunk := await self.process.stdout.read(32768):
                        total += len(chunk)
                        pending += chunk
                        while b"\n" in pending:
                            line, pending = pending.split(b"\n", 1)
                            log.write(line + b"\n")
                            text = line.decode(errors="replace")
                            try:
                                event = json.loads(text)
                            except ValueError:
                                event = {}
                            activity.consume(event)
                            if isinstance(event, dict) and event.get("type") == "result":
                                result_event = event
                            if (
                                isinstance(event, dict)
                                and event.get("session_id") == task.get("session_id")
                                and event.get("type") in {"system", "result", "assistant"}
                            ):
                                session_ready = True
                            fragment = ""
                            if isinstance(event, dict) and event.get("type") == "stream_event":
                                delta = event.get("event", {}).get("delta", {})
                                if delta.get("type") == "text_delta":
                                    fragment = delta.get("text", "")
                                    had_delta = True
                            elif isinstance(event, dict) and event.get("type") == "assistant":
                                if had_delta:
                                    fragment = "\n"
                                    for block in event.get("message", {}).get("content", []):
                                        if (
                                            isinstance(block, dict)
                                            and block.get("type") == "tool_use"
                                        ):
                                            fragment += "调用 " + block.get("name", "") + "\n"
                                    had_delta = False
                                else:
                                    fragment = readable_output(text)[0] + "\n"
                            else:
                                fragment = readable_output(text)[0]
                                if fragment:
                                    fragment += "\n"
                            if fragment:
                                terminal.write(fragment.replace("\n", "\r\n").encode())
                                terminal.flush()
                        if len(pending) > max(1_000_000, min(self.settings.log_limit, 8_000_000)):
                            error = "单条运行事件过大，任务已停止"
                            await self.terminate(self.process)
                            await self.process.stdout.read()
                            pending = b""
                            break
                    if pending:
                        log.write(pending)
                        terminal.write(pending)
                code = await self.process.wait()
        except asyncio.CancelledError:
            error = "服务停止，任务已中断"
            raise
        except Exception as exc:
            error = str(exc)[:500]
        finally:
            await self.terminate(self.process)
            if self.process and self.process.stdout:
                await self.process.stdout.read()
                await self.process.wait()
            async with self.lock:
                latest = await self.get(task["id"])
                result = result_event
                if result and result.get("is_error") and not error:
                    error = str(result.get("result") or "; ".join(result.get("errors", [])))[:500]
                if latest["status"] == "running":
                    failed = error or code != 0 or (result and result.get("is_error"))
                    latest.update(
                        status="interrupted"
                        if self.stopping
                        else "failed"
                        if failed
                        else "completed",
                        finished_at=utcnow(),
                        error=error,
                        result=str((result or {}).get("result", "")),
                    )
                latest.update(exit_code=code, output_bytes=total, session_ready=session_ready)
                await self.store.save_entity("claude_task", latest)
                activity.emit(
                    (activity.submission_state or "idle")
                    if latest["status"] == "completed"
                    else "idle",
                    "done",
                    error
                    or {
                        "completed": "本轮任务已完成",
                        "cancelled": "任务已取消",
                        "interrupted": "任务已中断",
                        "failed": "任务执行异常，请检查运行环境",
                    }.get(latest["status"], "本轮执行结束"),
                )
            if model_token:
                self.models.sessions.pop(model_token, None)

    async def close(self):
        self.stopping = True
        if self.worker:
            self.worker.cancel()
            await asyncio.gather(self.worker, return_exceptions=True)

    async def resize_terminal(self, id, cols, rows):
        if (
            type(cols) is not int
            or type(rows) is not int
            or not (20 <= cols <= 500 and 5 <= rows <= 200)
        ):
            raise ValueError("终端尺寸无效")
        async with self.lock:
            task = await self.get(id)
            if task.get("mode") != "terminal" or task["status"] in TERMINAL:
                return
            if (task.get("terminal_cols"), task.get("terminal_rows")) != (cols, rows):
                task.update(terminal_cols=cols, terminal_rows=rows)
                await self.store.save_entity("claude_task", task)
            if self.active_id == id and self.pty:
                self.pty.resize(cols, rows)

    async def input_terminal(self, id, data):
        if isinstance(data, str):
            data = data.encode()
        if not isinstance(data, bytes) or len(data) > 32768:
            raise ValueError("终端输入过长")
        if (
            self.active_id != id
            or not self.pty
            or not self.process
            or self.process.returncode is not None
        ):
            raise HTTPException(409, "终端尚未就绪或已结束")
        await self.pty.write(data)

    async def run_terminal(self, task):
        error, code, total = None, None, 0
        model_token = None
        terminal = PtyProcess()
        try:
            await self.wait_ready()
            with tempfile.TemporaryDirectory(prefix="toolbox-cli-") as directory:
                config = Path(directory) / "mcp.json"
                config.write_text(
                    json.dumps(
                        {
                            "mcpServers": {
                                "kali-toolbox": {
                                    "type": "http",
                                    "url": self.settings.agent_service_url.rstrip("/") + "/mcp",
                                    "headers": {"Authorization": "Bearer ${KALI_MCP_TOKEN}"},
                                }
                            }
                        }
                    )
                )
                env = {
                    k: v
                    for k, v in os.environ.items()
                    if k
                    not in {
                        "KALI_ADMIN_TOKEN",
                        "KALI_WORKER_TOKEN",
                        "CLAUDE_PROMPT",
                        "CLAUDE_PROMPT_FILE",
                    }
                }
                args, overrides = terminal_command(env, config, task, self.settings.claude_command)
                env.update(overrides)
                model_token = self.prepare_model_env(env, task)
                # Let Claude own scrolling, mouse selection and menu clicks in the PTY.
                # Explicit launch-command settings still take precedence.
                env.setdefault("CLAUDE_CODE_NO_FLICKER", "1")
                env.update(
                    KALI_MCP_TOKEN=self.settings.mcp_token,
                    TERM="xterm-256color",
                    COLORTERM="truecolor",
                    COLORFGBG="0;15",
                )
                env.pop("NO_COLOR", None)
                root = Path(
                    env.get("CLAUDE_CONFIG_DIR", self.settings.data_dir / "claude-config")
                ).resolve()
                root.mkdir(parents=True, exist_ok=True)
                env["CLAUDE_CONFIG_DIR"] = str(root)
                preferences = root / ".claude.json"
                value = json.loads(preferences.read_text()) if preferences.exists() else {}
                value.setdefault("theme", "light")
                value.setdefault("hasCompletedOnboarding", True)
                preferences.write_text(json.dumps(value))
                skills = (self.settings.data_dir / "claude-skills").resolve()
                if (skills / ".claude/skills").is_dir():
                    args.extend(["--add-dir", str(skills)])
                args.extend(["--", task["prompt"]])
                workdir = Path(env.get("CLAUDE_WORKDIR", str(self.settings.workspace_dir)))
                workdir.mkdir(parents=True, exist_ok=True)
                async with self.lock:
                    latest = await self.get(task["id"])
                    if latest["status"] != "running":
                        return
                    self.process = await terminal.start(
                        args,
                        env,
                        workdir,
                        latest.get("terminal_cols", 120),
                        latest.get("terminal_rows", 32),
                    )
                    self.pty = terminal
                with (self.directory / (task["id"] + ".terminal")).open("wb") as log:
                    while chunk := await terminal.read():
                        remaining = self.settings.log_limit - total
                        log.write(chunk[:remaining])
                        log.flush()
                        total += min(len(chunk), remaining)
                        if len(chunk) > remaining:
                            error = "输出超过日志上限，任务已停止"
                            await self.terminate(self.process)
                            break
                code = await self.process.wait()
        except asyncio.CancelledError:
            error = "服务停止，终端已中断"
            raise
        except Exception as exc:
            error = str(exc)[:500]
        finally:
            await self.terminate(self.process)
            if self.process:
                await self.process.wait()
            self.pty = None
            terminal.close()
            async with self.lock:
                latest = await self.get(task["id"])
                if latest["status"] == "running":
                    latest.update(
                        status="interrupted"
                        if self.stopping
                        else "failed"
                        if error or code != 0
                        else "completed",
                        finished_at=utcnow(),
                        error=error,
                    )
                latest.update(exit_code=code, output_bytes=total)
                await self.store.save_entity("claude_task", latest)
            if model_token:
                self.models.sessions.pop(model_token, None)


def router(manager):
    api = APIRouter(prefix="/api/claude")

    @api.get("/status")
    async def info():
        return manager.info()

    @api.get("/tasks")
    async def tasks(
        limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0), status: str = ""
    ):
        rows = group_sessions(await manager.store.entities("claude_task"))
        if status:
            rows = [x for x in rows if x["status"] == status]
        return {
            "items": [
                {k: v for k, v in x.items() if k not in {"prompt", "result"}}
                for x in rows[offset : offset + limit]
            ],
            "total": len(rows),
        }

    @api.post("/tasks", status_code=201)
    async def create(body: TaskInput):
        return await manager.create(body)

    @api.get("/tasks/{id}")
    async def detail(id: str):
        task = await manager.get(id)
        output, truncated, _ = manager.tail(task["id"])
        return {**task, "output": output, "output_truncated": truncated}

    @api.get("/tasks/{id}/terminal")
    async def terminal(id: str, request: Request, offset: int = Query(0, ge=0)):
        task = await manager.get(id)
        path = manager.directory / (task["id"] + ".terminal")

        async def stream():
            import codecs

            position = offset
            decoder = codecs.getincrementaldecoder("utf-8")("replace")
            while not await request.is_disconnected():
                chunk = b""
                if path.exists():
                    with path.open("rb") as file:
                        file.seek(position)
                        chunk = file.read(32768)
                if chunk:
                    position += len(chunk)
                    text = decoder.decode(chunk)
                    yield "data: " + json.dumps({"text": text, "offset": position}) + "\n\n"
                    continue
                current = await manager.get(id)
                if current["status"] in TERMINAL:
                    yield (
                        "data: "
                        + json.dumps(
                            {
                                "done": True,
                                "status": current["status"],
                                "offset": position,
                                "text": decoder.decode(b"", final=True),
                            }
                        )
                        + "\n\n"
                    )
                    return
                yield ": keepalive\n\n"
                await asyncio.sleep(0.2)

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @api.delete("/tasks/{id}")
    async def delete_task(id: str):
        return await manager.delete(id)

    @api.post("/tasks/{id}/cancel")
    async def cancel(id: str):
        return await manager.cancel(id)

    @api.websocket("/tasks/{id}/terminal/ws")
    async def terminal_socket(id: str, websocket: WebSocket):
        await websocket.accept()
        jobs = []
        try:
            auth = await asyncio.wait_for(websocket.receive_json(), timeout=5)
            expected = manager.settings.admin_token or manager.settings.mcp_token
            supplied = auth.get("token", "") if isinstance(auth, dict) else ""
            if not isinstance(supplied, str) or not secrets.compare_digest(
                supplied.encode(), expected.encode()
            ):
                await websocket.close(1008, "访问令牌无效")
                return
            task = await manager.get(id)
            await websocket.send_json(
                {
                    "type": "state",
                    "status": task["status"],
                    "mode": task.get("mode", "batch"),
                    "cols": task.get("terminal_cols", 120),
                    "rows": task.get("terminal_rows", 32),
                }
            )
            if task.get("mode") == "terminal":
                await manager.resize_terminal(id, auth.get("cols", 120), auth.get("rows", 32))

            async def output():
                path = manager.directory / (task["id"] + ".terminal")
                position, previous = 0, None
                while True:
                    chunk = b""
                    if path.exists():
                        with path.open("rb") as log:
                            log.seek(position)
                            chunk = log.read(32768)
                    if chunk:
                        position += len(chunk)
                        await websocket.send_bytes(chunk)
                        continue
                    current = await manager.get(id)
                    if current["status"] in TERMINAL:
                        await websocket.send_json({"type": "done", "status": current["status"]})
                        return
                    interactive = bool(
                        current.get("mode") == "terminal"
                        and manager.active_id == id
                        and manager.pty
                        and manager.process
                        and manager.process.returncode is None
                    )
                    state = (current["status"], interactive)
                    if state != previous:
                        await websocket.send_json(
                            {
                                "type": "ready",
                                "status": current["status"],
                                "interactive": interactive,
                            }
                        )
                        previous = state
                    await asyncio.sleep(0.04)

            async def receive():
                while True:
                    message = await websocket.receive()
                    if message["type"] == "websocket.disconnect":
                        return
                    if message.get("bytes") is not None:
                        await manager.input_terminal(id, message["bytes"])
                        continue
                    frame = json.loads(message["text"])
                    if not isinstance(frame, dict):
                        raise ValueError("终端消息格式错误")
                    if frame.get("type") == "input":
                        await manager.input_terminal(id, frame.get("data"))
                    elif frame.get("type") == "resize":
                        await manager.resize_terminal(id, frame.get("cols"), frame.get("rows"))
                    else:
                        raise ValueError("未知终端消息")

            jobs = [asyncio.create_task(output()), asyncio.create_task(receive())]
            done, _ = await asyncio.wait(jobs, return_when=asyncio.FIRST_COMPLETED)
            for job in done:
                job.result()
            await websocket.close()
        except (WebSocketDisconnect, asyncio.CancelledError):
            pass
        except (HTTPException, ValueError, TimeoutError, OSError) as exc:
            try:
                await websocket.close(1008, str(getattr(exc, "detail", exc))[:100])
            except (RuntimeError, WebSocketDisconnect):
                pass
        finally:
            for job in jobs:
                job.cancel()
            with anyio.CancelScope(shield=True):
                await asyncio.gather(*jobs, return_exceptions=True)

    return api
