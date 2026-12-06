from typing import Annotated, Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from server.models import NAME, Toolset, ToolSpec


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Proposal(StrictModel):
    kind: Literal["tool", "skill", "agent", "toolset"] = "tool"
    target: str = Field(pattern=NAME)
    title: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=1, max_length=4000)
    content: dict[str, Any]
    evidence: list[str] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def validate_content(self):
        if self.kind == "tool":
            spec = ToolSpec.model_validate(self.content)
            if (
                spec.name != self.target
                or self.target.startswith(("evolution_", "experience_", "toolbox_", "cve_"))
                or self.target == "knowledge_search"
            ):
                raise ValueError("候选工具名称不一致或为保留名称")
            self.content = spec.model_dump()
        elif self.kind == "toolset":
            spec = Toolset.model_validate(self.content)
            if spec.id != self.target:
                raise ValueError("工具集标识不一致")
            self.content = spec.model_dump()
        else:
            text = self.content.get("markdown", "")
            if not isinstance(text, str) or len(text) > 32000 or not text.startswith("---\n"):
                raise ValueError("内容必须是带 YAML frontmatter 的 Markdown，最多 32000 字符")
            parts = text.split("---", 2)
            if len(parts) != 3:
                raise ValueError("Markdown frontmatter 未闭合")
            try:
                meta = yaml.safe_load(parts[1])
            except yaml.YAMLError as exc:
                raise ValueError("Markdown frontmatter 无效") from exc
            if (
                not isinstance(meta, dict)
                or meta.get("name") != self.target
                or not meta.get("description")
            ):
                raise ValueError("frontmatter 需要匹配的 name 和 description")
            allowed = (
                {"name", "description", "model", "tools", "disallowedTools"}
                if self.kind == "agent"
                else {
                    "name",
                    "description",
                    "disable-model-invocation",
                    "user-invocable",
                    "argument-hint",
                }
            )
            if set(meta) - allowed:
                raise ValueError("候选中不允许添加 hooks、权限或 MCP 连接配置")
            self.content = {"markdown": text}
        return self


class Case(StrictModel):
    id: str = Field(pattern=NAME)
    arguments: dict[str, Any] = Field(default_factory=dict)
    stdout_equals: str | None = Field(default=None, max_length=16000)
    stdout_contains: str | None = Field(default=None, max_length=4000)
    exit_code: int = 0
    max_duration_ms: int = Field(default=10000, ge=1, le=30000)

    @model_validator(mode="after")
    def assertion_required(self):
        if self.stdout_equals is None and not self.stdout_contains:
            raise ValueError("每条用例至少需要一个非空输出断言，不能只检查退出码")
        return self


class Suite(StrictModel):
    target: str = Field(pattern=NAME)
    cases: list[Case] = Field(min_length=2, max_length=12)

    @model_validator(mode="after")
    def unique(self):
        if len({case.id for case in self.cases}) != len(self.cases):
            raise ValueError("用例标识不能重复")
        return self


class Observation(StrictModel):
    status: Literal["success", "failed", "timeout", "error"]
    stdout: str = Field(default="", max_length=65536)
    stderr: str = Field(default="", max_length=65536)
    exit_code: int | None = None
    duration_ms: int = Field(default=0, ge=0)
    truncated: bool = False


class WorkerReport(StrictModel):
    lease: str
    baseline: list[Observation]
    candidate: list[Observation]
    environment: str = Field(min_length=1, max_length=300)


class Experience(StrictModel):
    title: str = Field(min_length=1, max_length=120)
    problem: str = Field(min_length=1, max_length=4000)
    solution: str = Field(min_length=1, max_length=8000)
    scope: str = Field(default="project", min_length=1, max_length=120)
    evidence: list[Annotated[str, Field(max_length=2000)]] = Field(
        default_factory=list, max_length=1000
    )
    tags: list[str] = Field(default_factory=list, max_length=12)
    tool: str | None = Field(default=None, pattern=NAME)
    revision: str | None = None
    expires_at: str | None = None


class Event(StrictModel):
    id: str = Field(min_length=1, max_length=128)
    event: str = Field(max_length=80)
    session_id: str = Field(default="", max_length=128)
    agent_id: str = Field(default="main", max_length=128)
    tool_call_id: str = Field(default="", max_length=128)
    tool: str = Field(default="", max_length=128)
    summary: str = Field(default="", max_length=4000)


class Decision(StrictModel):
    note: str = Field(min_length=1, max_length=2000)


class Rollback(Decision):
    revision: str = Field(pattern=r"^[0-9a-f]{64}$")
    expected_revision: str = Field(pattern=r"^[0-9a-f]{64}$")
