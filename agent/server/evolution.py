"""Versioned proposals and a durable, leased evaluation queue.

The API never executes candidate code. A separately authenticated host worker runs
it in disposable containers and returns raw observations; grading stays here.
"""

import json
import secrets
import time
from uuid import uuid4

from fastapi import HTTPException

from server.dependencies import inventory, missing
from server.evolution_models import Proposal, Suite, WorkerReport
from server.models import ToolSpec
from server.registry import digest
from server.store import utcnow


class Evolution:
    def __init__(self, registry, store, settings, lock):
        self.registry, self.store, self.settings, self.lock = registry, store, settings, lock
        self.refresh = None
        self.toolchains = None
        self.upgrade_until = 0.0

    async def get(self, kind, id):
        cursor = await self.store.db.execute(
            "SELECT body FROM entities WHERE kind=? AND id=?", (kind, id)
        )
        row = await cursor.fetchone()
        return json.loads(row[0]) if row else None

    async def required(self, kind, id):
        item = await self.get(kind, id)
        if item is None:
            raise HTTPException(404, "记录不存在")
        return item

    async def current(self, kind, target):
        if kind == "tool":
            spec = self.registry.tools.get(target)
            return spec.model_dump() if spec else None
        if kind == "toolset":
            return await self.get("toolsets", target)
        item = await self.get("artifact", f"{kind}:{target}")
        return item["content"] if item else None

    async def propose(self, body: Proposal, id=None):
        async with self.lock:
            if id:
                old = await self.required("proposal", id)
                if old["state"] not in {"draft", "failed", "rejected", "waiting_dependencies"}:
                    raise HTTPException(409, "此候选已冻结，请复制为新候选")
            baseline = await self.current(body.kind, body.target)
            item = dict(
                body.model_dump(),
                id=id or uuid4().hex,
                state="draft",
                created_at=utcnow(),
                base_revision=digest(baseline) if baseline else None,
                baseline=baseline,
                revision=digest(body.content),
                attempts=0,
                report=None,
            )
            await self.store.save_entity("proposal", item)
            return item

    async def save_suite(self, suite: Suite):
        async with self.lock:
            item = dict(suite.model_dump(), id=suite.target, revision=digest(suite.model_dump()))
            await self.store.save_entity("suite", item)
            return item

    async def evaluate(self, id):
        async with self.lock:
            item = await self.required("proposal", id)
            if item["state"] not in {"draft", "failed", "passed"}:
                raise HTTPException(409, "候选当前不可评测")
            if item["kind"] != "tool":
                item.update(
                    state="review_required",
                    report={"validation": "结构校验通过，需人工审阅内容与权限"},
                )
            else:
                suite = await self.required("suite", item["target"])
                if item["attempts"] >= self.settings.evaluation_attempts:
                    raise HTTPException(409, "已达到候选评测次数上限")
                item.update(state="queued", suite=suite, report=None)
                spec = ToolSpec.model_validate(item["content"])
                if self.toolchains and missing(spec.dependencies):
                    job = await self.toolchains.request_locked(spec.dependencies)
                    item.update(state="waiting_dependencies", toolchain_job=job["id"])
            await self.store.save_entity("proposal", item)
            return item

    async def claim(self):
        async with self.lock:
            if time.monotonic() < self.upgrade_until:
                return None
            for item in sorted(
                await self.store.entities("proposal"), key=lambda p: p["created_at"]
            ):
                expired = item["state"] == "evaluating" and item.get("lease_until", 0) < time.time()
                if item["state"] != "queued" and not expired:
                    continue
                if item["attempts"] >= self.settings.evaluation_attempts:
                    item.update(state="failed", report={"error": "Worker 租约过期，已达到重试上限"})
                    await self.store.save_entity("proposal", item)
                    continue
                item.update(
                    state="evaluating",
                    lease=secrets.token_urlsafe(24),
                    lease_until=time.time() + self.settings.evaluation_lease_seconds,
                    attempts=item["attempts"] + 1,
                )
                await self.store.save_entity("proposal", item)
                return item
        return None

    @staticmethod
    def grade(cases, observations):
        results = []
        for case, output in zip(cases, observations, strict=True):
            passed = (
                output.status == "success"
                and not output.truncated
                and output.exit_code == case["exit_code"]
                and output.duration_ms <= case["max_duration_ms"]
            )
            if case.get("stdout_equals") is not None:
                passed &= output.stdout == case["stdout_equals"]
            if case.get("stdout_contains") is not None:
                passed &= case["stdout_contains"] in output.stdout
            results.append({"id": case["id"], "passed": bool(passed), **output.model_dump()})
        return results

    async def complete(self, id, report: WorkerReport):
        async with self.lock:
            item = await self.required("proposal", id)
            if (
                item["state"] != "evaluating"
                or item.get("lease_until", 0) < time.time()
                or not secrets.compare_digest(item.get("lease", ""), report.lease)
            ):
                raise HTTPException(409, "Worker 租约已失效")
            cases = item["suite"]["cases"]
            if len(report.candidate) != len(cases) or len(report.baseline) != (
                len(cases) if item["baseline"] else 0
            ):
                raise ValueError("评测结果数量不匹配")
            candidate = self.grade(cases, report.candidate)
            baseline = self.grade(cases, report.baseline) if item["baseline"] else []
            passed = all(row["passed"] for row in candidate)
            item.update(
                state="passed" if passed else "failed",
                report={
                    "candidate": candidate,
                    "baseline": baseline,
                    "environment": report.environment,
                    "passed": passed,
                    "improved": passed and any(not row["passed"] for row in baseline),
                    "evaluated_at": utcnow(),
                    "suite_revision": item["suite"]["revision"],
                },
            )
            item.pop("lease", None)
            await self.store.save_entity("proposal", item)
            # Explicit operator allowlist, never configurable through agent-facing tools.
            auto = (
                passed
                and item["report"]["improved"]
                and item["target"] in self.settings.auto_publish_tools
                and item["baseline"]
                and self.settings.admin_token
                and item["content"]["command"] == item["baseline"]["command"]
                and item["content"]["timeout"] <= item["baseline"]["timeout"]
                and item["content"]["resource_locks"] == item["baseline"]["resource_locks"]
                and item["content"]["workspace_mode"] == item["baseline"]["workspace_mode"]
                and item["content"]["input_schema"] == item["baseline"]["input_schema"]
                and item["content"]["enabled"] == item["baseline"]["enabled"]
                and item["content"].get("dependencies") == item["baseline"].get("dependencies")
                and item["content"].get("input_mode") == item["baseline"].get("input_mode")
            )
            if auto:
                try:
                    await self._publish(item, "预设自动发布规则", automatic=True)
                except HTTPException as exc:
                    item["report"]["auto_publish_blocked"] = exc.detail
                    await self.store.save_entity("proposal", item)
            return self.public(item)

    @staticmethod
    def public(item):
        return {key: value for key, value in item.items() if key not in {"lease", "lease_until"}}

    async def publish(self, id, note):
        async with self.lock:
            item = await self.required("proposal", id)
            await self._publish(item, note)
            return self.public(item)

    async def _publish(self, item, note, automatic=False):
        if item["state"] not in {"passed", "review_required"}:
            raise HTTPException(409, "候选必须先完成评测或结构校验")
        current = await self.current(item["kind"], item["target"])
        if (digest(current) if current else None) != item["base_revision"]:
            raise HTTPException(409, "正式版本已变化，请基于新版本重新提交")
        if item["kind"] == "tool":
            if missing(ToolSpec.model_validate(item["content"]).dependencies):
                raise HTTPException(409, "依赖未就绪，请先安装并重新评测")
            suite = await self.required("suite", item["target"])
            if suite["revision"] != item["report"]["suite_revision"]:
                raise HTTPException(409, "评测标准已变化，请重新评测")
        release = {
            "id": uuid4().hex,
            "kind": item["kind"],
            "target": item["target"],
            "before": current,
            "after": item["content"],
            "revision": item["revision"],
            "proposal_id": item["id"],
            "note": note,
            "automatic": automatic,
            "created_at": utcnow(),
            "state": "prepared",
        }
        await self.store.save_entity("release", release)
        await self.activate(item["kind"], item["target"], item["content"])
        release["state"] = "active"
        await self.store.save_entity("release", release)
        item.update(state="published", published_at=utcnow(), release_id=release["id"])
        await self.store.save_entity("proposal", item)

    async def activate(self, kind, target, content):
        if kind == "tool":
            specs = [s for s in self.registry.tools.values() if s.name != target]
            if content is not None:
                specs.append(ToolSpec.model_validate(content))
            elif any(target in s["tools"] for s in await self.store.entities("toolsets")):
                raise HTTPException(409, "工具仍被工具集引用，请先移除关联")
            self.registry.replace(specs)
            if self.refresh:
                await self.refresh()
        elif kind == "toolset":
            if content is None:
                await self.store.delete_entity("toolsets", target)
            else:
                for name in content["tools"]:
                    self.registry.get(name)
                await self.store.save_entity("toolsets", content)
        else:
            if content is None:
                await self.store.delete_entity("artifact", f"{kind}:{target}")
            else:
                await self.store.save_entity(
                    "artifact",
                    {
                        "id": f"{kind}:{target}",
                        "kind": kind,
                        "target": target,
                        "content": content,
                        "revision": digest(content),
                    },
                )

    async def rollback_release(self, id, note):
        async with self.lock:
            release = await self.required("release", id)
            current = await self.current(release["kind"], release["target"])
            if release["state"] != "active" or current != release["after"]:
                raise HTTPException(409, "当前版本已变化，不能回滚此发布")
            release.update(state="rolling_back", rollback_note=note)
            await self.store.save_entity("release", release)
            try:
                await self.activate(release["kind"], release["target"], release["before"])
            except Exception:
                release["state"] = "active"
                await self.store.save_entity("release", release)
                raise
            release.update(state="rolled_back", rollback_note=note, rolled_back_at=utcnow())
            await self.store.save_entity("release", release)
            proposal = await self.required("proposal", release["proposal_id"])
            proposal["state"] = "rolled_back"
            await self.store.save_entity("proposal", proposal)
            return release

    async def recover(self):
        # A restart between config replacement and journaling is reconciled by content hash.
        for release in await self.store.entities("release"):
            if release["state"] not in {"prepared", "active", "rolling_back", "rolled_back"}:
                continue
            current = await self.current(release["kind"], release["target"])
            if release["state"] == "prepared":
                release["state"] = "active" if current == release["after"] else "interrupted"
                await self.store.save_entity("release", release)
            if release["state"] == "rolling_back":
                release["state"] = "rolled_back" if current == release["before"] else "active"
                await self.store.save_entity("release", release)
            proposal = await self.required("proposal", release["proposal_id"])
            if release["state"] == "active":
                proposal.update(state="published", release_id=release["id"])
                await self.store.save_entity("proposal", proposal)
            elif release["state"] == "rolled_back":
                proposal["state"] = "rolled_back"
                await self.store.save_entity("proposal", proposal)

    async def context(self, target):
        spec = self.registry.tools.get(target)
        runs = (await self.store.runs(100))["items"]
        failures = [
            await self.store.run(r["id"])
            for r in runs
            if r["name"] == target and r["status"] in {"failed", "timeout"}
        ][:5]
        return {
            "tool": spec.model_dump() if spec else None,
            "revision": self.registry.revision(target) if spec else None,
            "tool_schema": ToolSpec.model_json_schema(),
            "environment": inventory(target, 30),
            "failures": failures,
            "proposals": [
                self.public(p)
                for p in await self.store.entities("proposal")
                if p["target"] == target
            ][-5:],
        }
