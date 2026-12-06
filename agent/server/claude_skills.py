"""Bundled Claude skills and persistent activation settings."""

import os
import re
import shutil
from pathlib import Path

import yaml
from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from server.models import Toggle


class SkillInput(BaseModel):
    id: str = Field(min_length=1, max_length=128)
    name: str = Field(default="", max_length=120)
    description: str = Field(min_length=1, max_length=1000)
    body: str = Field(default="", max_length=200000)


class ClaudeSkills:
    def __init__(self, store, settings, lock):
        self.store, self.settings, self.lock = store, settings, lock
        self.source = settings.claude_skills_dir.resolve()
        self.directory = (settings.data_dir / "claude-skills").resolve()
        self.installed = self.directory / ".claude/skills"
        self.custom = self.directory / "custom"

    def root(self, id):
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,127}", id):
            raise HTTPException(404, "Skill 不存在")
        for base in (self.source, self.custom):
            path = base / id
            if not path.is_symlink() and path.is_dir():
                return path
        raise HTTPException(404, "Skill 不存在")

    def path(self, id):
        return self.root(id)

    def file(self, id, filename):
        root = self.path(id)
        path = (root / filename).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise HTTPException(404, "文件不存在")
        if path.stat().st_size > 1_000_000:
            raise HTTPException(413, "文件超过 1 MB")
        try:
            return path.read_text(encoding="utf-8")
        except UnicodeDecodeError as exc:
            raise HTTPException(415, "此文件不支持文本预览") from exc

    async def items(self):
        states = {x["id"]: x["enabled"] for x in await self.store.entities("claude_skill")}
        items, seen = [], set()
        for base, custom in ((self.source, False), (self.custom, True)):
            if not base.is_dir():
                continue
            for path in sorted(base.glob("*/SKILL.md")):
                id = path.parent.name
                if id in seen:
                    continue
                if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,127}", id) or path.parent.is_symlink():
                    continue
                seen.add(id)
                error, meta = None, {}
                try:
                    text = self.file(id, "SKILL.md")
                    parts = text.split("---", 2)
                    if len(parts) != 3 or parts[0].strip():
                        raise ValueError("SKILL.md 缺少 YAML 元数据")
                    meta = yaml.safe_load(parts[1])
                    if not isinstance(meta, dict):
                        raise ValueError("Skill 元数据格式错误")
                    if not isinstance(meta.get("description"), str) or not meta["description"].strip():
                        raise ValueError("Skill 缺少 description")
                    if "name" in meta and not isinstance(meta["name"], str):
                        raise ValueError("Skill 名称格式错误")
                except (ValueError, yaml.YAMLError, HTTPException) as exc:
                    error, meta = str(getattr(exc, "detail", exc)), {}
                items.append(
                    {
                        "id": id,
                        "name": meta.get("name") or id,
                        "description": meta.get("description", ""),
                        "manual_only": meta.get("disable-model-invocation") is True,
                        "argument_hint": str(meta.get("argument-hint", "")),
                        "enabled": states.get(id, True) and not error,
                        "error": error,
                        "custom": custom,
                    }
                )
        return items

    async def sync(self):
        self.installed.mkdir(parents=True, exist_ok=True)
        self.custom.mkdir(parents=True, exist_ok=True)
        enabled = {x["id"] for x in await self.items() if x["enabled"]}
        roots = {self.source, self.custom}
        # Only remove links owned by this catalogue, never user-created directories.
        for path in self.installed.iterdir():
            if (
                path.is_symlink()
                and path.resolve().parent in roots
                and path.name not in enabled
            ):
                path.unlink()
        for id in enabled:
            link = self.installed / id
            if not link.exists() and not link.is_symlink():
                link.symlink_to(self.root(id), target_is_directory=True)

    async def open(self):
        if not self.settings.claude_enabled:
            return
        await self.sync()
        config = os.environ.get("CLAUDE_CONFIG_DIR")
        if config:
            path = Path(config) / "skills"
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists() and not path.is_symlink():
                path.symlink_to(self.installed, target_is_directory=True)

    async def create(self, body: SkillInput):
        if not self.settings.claude_enabled:
            raise HTTPException(409, "当前镜像未启用 Claude Code")
        id = body.id.strip().lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,127}", id):
            raise HTTPException(
                422, "目录名只能用小写字母、数字、- 和 _，且以字母或数字开头"
            )
        if not body.description.strip():
            raise HTTPException(422, "描述不能为空")
        async with self.lock:
            if any(item["id"] == id for item in await self.items()):
                raise HTTPException(409, "Skill 已存在")
            self.custom.mkdir(parents=True, exist_ok=True)
            root = self.custom / id
            if root.exists() or root.is_symlink():
                raise HTTPException(409, "Skill 目录已存在")
            try:
                root.mkdir()
                meta = {
                    "name": body.name.strip() or id,
                    "description": body.description.strip(),
                }
                text = (
                    "---\n"
                    + yaml.safe_dump(meta, allow_unicode=True, sort_keys=False).strip()
                    + "\n---\n\n"
                    + body.body.strip()
                    + "\n"
                )
                (root / "SKILL.md").write_text(text, encoding="utf-8")
                await self.sync()
            except Exception:
                shutil.rmtree(root, ignore_errors=True)
                raise
            item = next((x for x in await self.items() if x["id"] == id), None)
            if item is None:
                raise HTTPException(500, "Skill 创建后未能加载")
            return item

    async def toggle(self, id, enabled):
        if not self.settings.claude_enabled:
            raise HTTPException(409, "当前镜像未启用 Claude Code")
        async with self.lock:
            item = next((x for x in await self.items() if x["id"] == id), None)
            if item is None:
                raise HTTPException(404, "Skill 不存在")
            if enabled and item["error"]:
                raise HTTPException(422, item["error"])
            await self.store.save_entity("claude_skill", {"id": id, "enabled": enabled})
            await self.sync()
            return {**item, "enabled": enabled}


def router(skills):
    api = APIRouter(prefix="/api/claude/skills")

    @api.get("")
    async def listing():
        return {"available": skills.settings.claude_enabled, "items": await skills.items()}

    @api.post("", status_code=201)
    async def create(body: SkillInput):
        return await skills.create(body)

    @api.get("/{id}")
    async def detail(id: str):
        item = next((x for x in await skills.items() if x["id"] == id), None)
        if item is None:
            raise HTTPException(404, "Skill 不存在")
        root = skills.path(id)
        files = sorted(
            str(p.relative_to(root))
            for p in root.rglob("*")
            if p.is_file() and p.resolve().is_relative_to(root)
        )
        return {**item, "files": files}

    @api.get("/{id}/file")
    async def content(id: str, path: str = Query("SKILL.md", max_length=1000)):
        return {"path": path, "content": skills.file(id, path)}

    @api.put("/{id}/enabled")
    async def toggle(id: str, body: Toggle):
        return await skills.toggle(id, body.enabled)

    return api
