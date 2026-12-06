import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

from server.models import PLACEHOLDER, ToolFile, ToolSpec
from server.store import utcnow
from server.tool_readiness import readiness


def digest(value: dict) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


class Registry:
    """Validated, atomic snapshots. Running calls keep their original ToolSpec."""

    def __init__(self, seed: Path, data_dir: Path):
        self.path = data_dir / "tools.yaml"
        self.seed = seed
        self.tools: dict[str, ToolSpec] = {}
        self.versions_dir = data_dir / "versions"

    def load(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not self.path.exists():
            shutil.copyfile(self.seed, self.path)
        self.replace(self.parse(self.path.read_text()), persist=False)

    @staticmethod
    def parse(content: str) -> list[ToolSpec]:
        value = yaml.safe_load(content)
        # Preserve relative paths of legacy tools. New tools default to a task workspace.
        if isinstance(value, dict):
            for item in value.get("tools", []):
                if isinstance(item, dict):
                    item.setdefault("workspace_mode", "shared")
        return ToolFile.model_validate(value).tools

    def replace(self, specs: list[ToolSpec], persist=True):
        validated = ToolFile(tools=specs)
        for spec in validated.tools:
            self.snapshot(spec)
        if persist:
            temp = self.path.with_suffix(".tmp")
            temp.write_text(
                yaml.safe_dump(
                    validated.model_dump(),
                    allow_unicode=True,
                    sort_keys=False,
                )
            )
            os.replace(temp, self.path)
        self.tools = {spec.name: spec for spec in specs}

    def snapshot(self, spec: ToolSpec) -> str:
        revision = digest(spec.model_dump())
        directory = self.versions_dir / spec.name
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{revision}.json"
        if not path.exists():
            temp = path.with_suffix(".tmp")
            temp.write_text(
                json.dumps(
                    {"revision": revision, "created_at": utcnow(), "spec": spec.model_dump()},
                    ensure_ascii=False,
                )
            )
            temp.replace(path)
        return revision

    def history(self, name: str) -> list[dict]:
        if not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", name):
            raise ValueError("无效工具标识")
        rows = [json.loads(p.read_text()) for p in (self.versions_dir / name).glob("*.json")]
        return sorted(rows, key=lambda item: item["created_at"], reverse=True)

    def revision(self, name: str) -> str | None:
        return digest(self.tools[name].model_dump()) if name in self.tools else None

    def get(self, name: str) -> ToolSpec:
        if name not in self.tools:
            raise ValueError(f"工具不存在: {name}")
        return self.tools[name]

    def describe(self) -> list[dict]:
        return [
            dict(
                spec.model_dump(),
                revision=self.revision(spec.name),
                **readiness(spec),
            )
            for spec in self.tools.values()
        ]

    @staticmethod
    def arguments(spec: ToolSpec, arguments: dict[str, Any]) -> dict[str, Any]:
        values = dict(arguments)
        for name, schema in spec.input_schema.get("properties", {}).items():
            if name not in values and "default" in schema:
                values[name] = schema["default"]
        Draft202012Validator(spec.input_schema).validate(values)
        return values

    @staticmethod
    def argv(spec: ToolSpec, arguments: dict[str, Any]) -> list[str]:
        def substitute(match):
            name = match.group(1)
            if name not in arguments:
                raise ValueError(f"缺少命令参数: {name}")
            value = arguments[name]
            return str(value).lower() if isinstance(value, bool) else str(value)

        prefix = [spec.command, "-c", spec.script] if spec.script is not None else [spec.command]
        result = list(prefix)
        for index, arg in enumerate(spec.args):
            if isinstance(arg, str):
                missing = set(PLACEHOLDER.findall(arg)) - arguments.keys()
                if missing:
                    previous = spec.args[index - 1] if index else None
                    if (
                        not arg.startswith("-")
                        and isinstance(previous, str)
                        and previous.startswith("-")
                        and previous not in {"-", "--"}
                        and "=" not in previous
                        and not PLACEHOLDER.search(previous)
                    ):
                        raise ValueError("可选参数的选项名和值请放在同一个 when/args 参数组中")
                    continue
                result.append(PLACEHOLDER.sub(substitute, arg))
                continue
            # Presence, not truthiness: numeric 0 and an explicit empty string are valid values.
            if arg.when not in arguments or arguments[arg.when] is False:
                continue
            result.extend(PLACEHOLDER.sub(substitute, value) for value in arg.args)
        return result
