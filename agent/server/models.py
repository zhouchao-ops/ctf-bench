import re
from typing import Any, Literal

from jsonschema import Draft202012Validator, SchemaError
from pydantic import BaseModel, ConfigDict, Field, model_serializer, model_validator

from server.dependencies import Dependencies

NAME = r"^[a-z][a-z0-9_]{0,63}$"
PLACEHOLDER = re.compile(r"\{\{([a-z][a-z0-9_]*)\}\}")


class ArgumentGroup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    when: str = Field(pattern=NAME)
    args: list[str] = Field(min_length=1, max_length=32)


class ToolSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=NAME)
    title: str = Field(min_length=1, max_length=80)
    description: str = Field(min_length=1, max_length=1000)
    group: str = Field(default="自定义", min_length=1, max_length=40)
    command: str = Field(min_length=1, max_length=4096, pattern=r"^[^\x00]+$")
    args: list[str | ArgumentGroup] = Field(default_factory=list, max_length=64)
    script: str | None = Field(default=None, max_length=64000)
    input_schema: dict[str, Any] = Field(
        default_factory=lambda: {
            "type": "object",
            "properties": {},
            "additionalProperties": False,
        }
    )
    timeout: int = Field(default=20, ge=1, le=3600)
    enabled: bool = True
    dependencies: Dependencies = Field(default_factory=Dependencies)
    input_mode: Literal["argv", "json_stdin"] = "argv"

    @model_serializer(mode="wrap")
    def compatible_dump(self, handler):
        value = handler(self)
        if not self.dependencies.apt:
            value.pop("dependencies", None)
        if self.input_mode == "argv":
            value.pop("input_mode", None)
        return value

    resource_locks: list[str] = Field(default_factory=list, max_length=16)
    workspace_mode: Literal["task", "shared"] = "task"

    @model_validator(mode="after")
    def validate_schema(self):
        if self.script is not None and self.command not in {"python3", "/usr/bin/python3"}:
            raise ValueError("版本化处理脚本的执行程序必须为 python3 或 /usr/bin/python3")
        if self.script is not None:
            try:
                compile(self.script, "<tool-script>", "exec")
            except SyntaxError as exc:
                raise ValueError(f"Python 脚本语法错误: {exc}") from exc
        try:
            Draft202012Validator.check_schema(self.input_schema)
        except SchemaError as exc:
            raise ValueError(exc.message) from exc
        if self.input_schema.get("type") != "object":
            raise ValueError("input_schema 的 type 必须为 object")
        if self.input_schema.get("additionalProperties") is not False:
            raise ValueError("input_schema 必须设置 additionalProperties: false")
        props = self.input_schema.get("properties", {})
        for key, schema in props.items():
            if not re.fullmatch(NAME, key):
                raise ValueError(f"无效参数名: {key}")
            if not isinstance(schema, dict) or schema.get("type") not in {
                "string",
                "integer",
                "number",
                "boolean",
            }:
                raise ValueError("命令参数仅支持 string / integer / number / boolean")
        if any(not re.fullmatch(r"[a-zA-Z0-9_:/.-]{1,120}", key) for key in self.resource_locks):
            raise ValueError("资源锁名称无效")
        for arg in self.args:
            if isinstance(arg, ArgumentGroup) and arg.when not in props:
                raise ValueError(f"未定义条件参数: {arg.when}")
            for value in [arg] if isinstance(arg, str) else arg.args:
                for name in PLACEHOLDER.findall(value):
                    if name not in props:
                        raise ValueError(f"未定义参数: {name}")
        return self


class ToolFile(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tools: list[ToolSpec] = Field(max_length=200)

    @model_validator(mode="after")
    def unique(self):
        names = [tool.name for tool in self.tools]
        if len(names) != len(set(names)):
            raise ValueError("工具名称不能重复")
        return self


class Toolset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=NAME)
    name: str = Field(min_length=1, max_length=80)
    tools: list[str] = Field(default_factory=list, max_length=200)


class KnowledgeSource(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=NAME)
    name: str = Field(min_length=1, max_length=80)
    adapter: str = Field(default="custom", pattern=NAME)
    config: dict[str, Any] = Field(default_factory=dict)
    enabled: bool = False


class Invocation(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)
    context: "CallContext | None" = None


class CallContext(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str = Field(min_length=1, max_length=128)
    task_id: str = Field(default="main", min_length=1, max_length=128)
    agent_id: str = Field(default="main", min_length=1, max_length=128)
    tool_call_id: str = Field(default="", max_length=128)


class Toggle(BaseModel):
    enabled: bool


class RunResult(BaseModel):
    id: str
    status: Literal["queued", "running", "success", "failed", "timeout", "cancelled"]
    stdout: str = ""
    stderr: str = ""
    exit_code: int | None = None
    duration_ms: int
    truncated: bool = False
    stdout_bytes: int = 0
    stderr_bytes: int = 0
    stdout_offset: int = 0
    stderr_offset: int = 0
    output_truncated: bool = False
    interruption: str | None = None
