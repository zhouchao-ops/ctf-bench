import asyncio
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from jsonschema import ValidationError as SchemaValidationError
from pydantic import BaseModel, ValidationError

from server.agent_routes import router as agent_router
from server.claude_skills import ClaudeSkills
from server.claude_skills import router as skills_router
from server.claude_tasks import ClaudeTasks
from server.claude_tasks import router as claude_router
from server.cves import CveLibrary
from server.cves import router as cve_router
from server.evolution import Evolution
from server.evolution_models import Event
from server.evolution_routes import router as evolution_router
from server.experience import Events, Experiences
from server.experience_review import ExperienceReviewer
from server.experience_review_routes import router as review_router
from server.extensions import register_knowledge
from server.knowledge import Knowledge
from server.mcp import MCPBridge
from server.model_gateway import router as model_gateway_router
from server.model_service import ModelService
from server.model_service import router as model_router
from server.models import Invocation, KnowledgeSource, Toggle, Toolset, ToolSpec
from server.output import output_path
from server.overview import overview
from server.registry import Registry
from server.runner import Runner
from server.security import AccessGuard
from server.settings import Settings
from server.store import Store
from server.tasks import Tasks, TaskScope, normalize
from server.toolchains import Toolchains
from server.toolchains import router as toolchain_router
from server.transfers import Transfers
from server.transfers import router as transfer_router


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    registry = Registry(settings.tools_file, settings.data_dir)
    store = Store(settings.data_dir / "toolbox.db", settings.history_limit, settings.output_limit)
    tasks = Tasks(settings.data_dir / "tasks", settings.task_ttl)
    runner = Runner(registry, store, settings, tasks)
    knowledge = Knowledge(store)
    register_knowledge(knowledge)
    bridge = MCPBridge(runner, knowledge)
    mcp_app = bridge.server.http_app(path="/mcp", stateless_http=True)
    mutation_lock = asyncio.Lock()
    cves = CveLibrary(store, mutation_lock)
    bridge.cves = cves
    model_service = ModelService(settings)
    claude_tasks = ClaudeTasks(store, settings, mutation_lock, model_service)
    claude_skills = ClaudeSkills(store, settings, mutation_lock)
    evolution = Evolution(registry, store, settings, mutation_lock)
    experiences = Experiences(store, evolution)
    events = Events(store, settings, evolution)
    reviewer = ExperienceReviewer(experiences, settings, events.redact)
    toolchains = Toolchains(evolution, runner, reviewer)
    evolution.toolchains = toolchains

    async def record_failure(name, task_id, trace, result):
        await events.record(
            Event(
                id=f"run:{result.id}",
                event="PostToolUseFailure",
                tool=name,
                session_id=trace.session_id if trace else task_id,
                agent_id=trace.agent_id if trace else "main",
                tool_call_id=trace.tool_call_id if trace else result.id,
                summary=f"{result.status}: {result.stderr[:3500]}",
            )
        )

    runner.on_failure = record_failure
    evolution.refresh = bridge.refresh
    bridge.evolution, bridge.experiences = evolution, experiences
    knowledge.register("experience", experiences)
    started = time.monotonic()

    @asynccontextmanager
    async def lifespan(app):
        registry.load()
        settings.workspace_dir.mkdir(parents=True, exist_ok=True)
        await asyncio.to_thread(tasks.sweep, force=True)
        await store.open()
        await model_service.open()
        await experiences.open()
        await evolution.recover()
        await bridge.refresh()
        await reviewer.open()
        await claude_skills.open()
        await claude_tasks.open()

        async def maintain_tasks():
            while True:
                await asyncio.sleep(60)
                await asyncio.to_thread(tasks.sweep)

        maintenance = asyncio.create_task(maintain_tasks())
        try:
            async with mcp_app.lifespan(app):
                yield
        finally:
            maintenance.cancel()
            await asyncio.gather(maintenance, return_exceptions=True)
            await claude_tasks.close()
            await model_service.close()
            await runner.close()
            await reviewer.close()
            await store.close()

    app = FastAPI(
        title="启明",
        version="0.1.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.add_middleware(
        AccessGuard,
        token=settings.mcp_token,
        public_url=settings.public_url,
        admin_token=settings.admin_token,
        worker_token=settings.worker_token,
        console_no_auth=settings.console_no_auth,
    )
    app.add_middleware(TaskScope)
    app.state.bridge, app.state.knowledge = bridge, knowledge
    app.state.evolution, app.state.experiences = evolution, experiences
    app.state.reviewer = reviewer
    app.state.cves = cves
    app.state.claude_tasks = claude_tasks
    app.state.model_service = model_service
    app.state.claude_skills = claude_skills
    app.include_router(skills_router(claude_skills))
    app.include_router(claude_router(claude_tasks))
    app.include_router(agent_router(claude_tasks))
    app.include_router(model_router(model_service, claude_tasks))
    app.include_router(model_gateway_router(model_service))
    app.include_router(cve_router(cves))
    app.include_router(
        transfer_router(Transfers(registry, store, mutation_lock, experiences, bridge, toolchains))
    )
    app.include_router(evolution_router(evolution, experiences, events))

    app.include_router(review_router(reviewer))
    app.include_router(toolchain_router(toolchains))

    async def invalid(_, exc):
        return JSONResponse(status_code=422, content={"detail": str(exc)[:3000]})

    for exception in (ValueError, ValidationError, SchemaValidationError):
        app.add_exception_handler(exception, invalid)

    @app.exception_handler(RequestValidationError)
    async def request_invalid(request, exc):
        if request.url.path.startswith(("/api/model-service", "/api/experience-review")):
            # Pydantic's default error includes raw input, potentially an API key.
            return JSONResponse(
                status_code=422, content={"detail": "配置字段或类型无效，请检查输入"}
            )
        return await request_validation_exception_handler(request, exc)

    @app.exception_handler(TimeoutError)
    async def timeout_error(_, exc):
        return JSONResponse(status_code=504, content={"detail": "检索超时"})

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    @app.get("/api/status")
    async def status():
        return {
            "version": "0.1.0",
            "claude_enabled": claude_tasks.info()["available"],
            "transport": "Streamable HTTP",
            "uptime": round(time.monotonic() - started),
            "endpoint": settings.public_url.rstrip("/") + "/mcp",
            "active": runner.active,
            "queued": max(0, runner.pending - runner.active),
            "queue_limit": settings.queue_limit,
            "active_by_task": runner.by_task,
            "concurrency": settings.concurrency,
            "tools": len(registry.tools),
            "enabled_tools": sum(s.enabled for s in registry.tools.values()),
            "toolsets": len(await store.entities("toolsets")),
            "knowledge_sources": len(await knowledge.sources()),
            "stats": await store.stats(),
        }

    overview_cache = None
    overview_at = 0.0
    overview_lock = asyncio.Lock()

    @app.get("/api/overview")
    async def overview_data():
        nonlocal overview_cache, overview_at
        async with overview_lock:
            if overview_cache is None or time.monotonic() - overview_at > 2:
                overview_cache = await overview(store, settings, tasks, runner)
                overview_at = time.monotonic()
        return overview_cache

    @app.get("/api/tools")
    async def tools():
        return registry.describe()

    async def save_tool(spec: ToolSpec, name: str | None = None):
        async with mutation_lock:
            if spec.name == "knowledge_search" or spec.name.startswith(
                ("evolution_", "experience_", "toolbox_", "cve_")
            ):
                raise ValueError("工具名称为保留名称")
            if name is None and spec.name in registry.tools:
                raise HTTPException(409, "工具名称已存在")
            if name is not None:
                registry.get(name)
                if spec.name != name:
                    raise ValueError("编辑时不能修改工具标识")
            specs = [s for s in registry.tools.values() if s.name != spec.name] + [spec]
            registry.replace(specs)
            await toolchains.request_locked(spec.dependencies)
            await bridge.refresh()
        return spec

    @app.post("/api/tools", status_code=201)
    async def create_tool(spec: ToolSpec):
        return await save_tool(spec)

    @app.put("/api/tools/{name}")
    async def update_tool(name: str, spec: ToolSpec):
        return await save_tool(spec, name)

    @app.patch("/api/tools/{name}")
    async def toggle_tool(name: str, body: Toggle):
        async with mutation_lock:
            spec = registry.get(name).model_copy(update={"enabled": body.enabled})
            registry.replace([spec if s.name == name else s for s in registry.tools.values()])
            await bridge.refresh()
        return spec

    @app.delete("/api/tools/{name}")
    async def delete_tool(name: str):
        async with mutation_lock:
            registry.get(name)
            registry.replace([s for s in registry.tools.values() if s.name != name])
            for collection in await store.entities("toolsets"):
                collection["tools"] = [n for n in collection["tools"] if n != name]
                await store.save_entity("toolsets", collection)
            await bridge.refresh()
        return {"ok": True}

    @app.post("/api/tools/{name}/run")
    async def run_tool(name: str, body: Invocation):
        return await runner.run(name, body.arguments, context=body.context)

    @app.post("/api/tools/{name}/start", status_code=202)
    async def start_tool(name: str, body: Invocation):
        id = await runner.submit(name, body.arguments, context=body.context)
        return await runner.status(id)

    @app.post("/api/runs/{id}/cancel")
    async def cancel_run(id: str):
        return await runner.cancel(id)

    @app.get("/api/runs/{id}/output")
    async def run_output(
        id: str,
        stream: str = "stdout",
        offset: int = Query(0, ge=0),
        limit: int = Query(16384, ge=4, le=65536),
    ):
        return await runner.output(id, stream, offset, limit)

    @app.get("/api/runs/{id}/download")
    async def download_output(id: str, stream: str = "stdout"):
        result = await runner.status(id)
        if result.status in {"queued", "running"}:
            raise HTTPException(409, "执行中请使用增量输出接口")
        path = output_path(store.logs_dir, id, stream)
        if not path.exists():
            return Response(
                getattr(result, stream),
                media_type="text/plain",
                headers={"Content-Disposition": f'attachment; filename="{id}.{stream}.txt"'},
            )
        return FileResponse(
            path, media_type="text/plain; charset=utf-8", filename=f"{id}.{stream}.txt"
        )

    @app.get("/api/toolsets")
    async def toolsets():
        return await store.entities("toolsets")

    async def save_toolset(body: Toolset, create: bool):
        async with mutation_lock:
            exists = any(s["id"] == body.id for s in await store.entities("toolsets"))
            if create and exists:
                raise HTTPException(409, "工具集标识已存在")
            if not create and not exists:
                raise HTTPException(404, "工具集不存在")
            for name in body.tools:
                registry.get(name)
            await store.save_entity("toolsets", body.model_dump())
        return body

    @app.post("/api/toolsets", status_code=201)
    async def create_toolset(body: Toolset):
        return await save_toolset(body, True)

    @app.put("/api/toolsets/{id}")
    async def update_toolset(id: str, body: Toolset):
        if id != body.id:
            raise ValueError("编辑时不能修改工具集标识")
        return await save_toolset(body, False)

    @app.delete("/api/toolsets/{id}")
    async def delete_toolset(id: str):
        async with mutation_lock:
            await store.delete_entity("toolsets", id)
        return {"ok": True}

    @app.patch("/api/toolsets/{id}")
    async def toggle_toolset(id: str, body: Toggle):
        async with mutation_lock:
            collection = next((s for s in await store.entities("toolsets") if s["id"] == id), None)
            if not collection:
                raise HTTPException(404, "工具集不存在")
            registry.replace(
                [
                    s.model_copy(update={"enabled": body.enabled})
                    if s.name in collection["tools"]
                    else s
                    for s in registry.tools.values()
                ]
            )
            await bridge.refresh()
        return {"ok": True}

    @app.get("/api/knowledge")
    async def sources():
        return await knowledge.sources()

    @app.get("/api/knowledge/adapters")
    async def adapters():
        return sorted(knowledge.adapters)

    async def save_source(body: KnowledgeSource, create: bool):
        async with mutation_lock:
            exists = any(s["id"] == body.id for s in await knowledge.sources())
            if create and exists:
                raise HTTPException(409, "知识库标识已存在")
            if not create and not exists:
                raise HTTPException(404, "知识库不存在")
            if body.enabled and body.adapter not in knowledge.adapters:
                raise ValueError("请先注册适配器，再启用知识库")
            await store.save_entity("knowledge", body.model_dump())
            await bridge.refresh()
        return body

    @app.post("/api/knowledge", status_code=201)
    async def create_source(body: KnowledgeSource):
        return await save_source(body, True)

    @app.put("/api/knowledge/{id}")
    async def update_source(id: str, body: KnowledgeSource):
        if id != body.id:
            raise ValueError("编辑时不能修改知识库标识")
        return await save_source(body, False)

    @app.delete("/api/knowledge/{id}")
    async def delete_source(id: str):
        async with mutation_lock:
            await store.delete_entity("knowledge", id)
            await bridge.refresh()
        return {"ok": True}

    class Search(BaseModel):
        query: str
        limit: int = 5

    @app.post("/api/knowledge/{id}/search")
    async def search(id: str, body: Search):
        return await knowledge.search(id, body.query, body.limit)

    @app.get("/api/runs")
    async def runs(
        limit: int = Query(25, ge=1, le=100),
        offset: int = Query(0, ge=0),
        task: str | None = Query(None, pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$"),
    ):
        return await store.runs(limit, offset, task)

    @app.get("/api/runs/{id}")
    async def run_detail(id: str):
        result = await store.run(id)
        if not result:
            raise HTTPException(404, "记录不存在")
        return result

    @app.delete("/api/runs/{id}")
    async def delete_run(id: str):
        if not await store.run(id):
            raise HTTPException(404, "记录不存在")
        await store.delete_run(id)
        return {"deleted": id}

    @app.get("/api/tasks")
    async def task_list():
        return tasks.listing(runner.by_task)

    @app.delete("/api/tasks/{id}")
    async def task_release(id: str):
        name = normalize(id)
        if id != name:
            raise ValueError("无效任务标识")
        if name in tasks.leases or await store.active(name):
            raise HTTPException(409, "任务仍有执行中的调用")
        return {"id": name, "released": await asyncio.to_thread(tasks.release, name)}

    if settings.web_dir.exists():

        @app.get("/")
        async def index():
            return FileResponse(
                settings.web_dir / "index.html", headers={"Cache-Control": "no-cache"}
            )

        app.mount("/assets", StaticFiles(directory=settings.web_dir / "assets"), name="assets")
    app.mount("/", mcp_app)
    return app
