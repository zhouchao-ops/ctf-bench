"""Configuration and bounded, structured outputs for the experience reviewer."""

import json
import re
import unicodedata
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator

from server.evolution_models import StrictModel


class ReviewConfig(StrictModel):
    enabled: bool = False
    protocol: Literal["openai", "anthropic"] = "openai"
    token_parameter: Literal["max_tokens", "max_completion_tokens"] = "max_tokens"
    base_url: str = "https://api.example.com/v1"
    model: str = Field(default="", max_length=200)
    api_key: SecretStr = SecretStr("")
    require_api_key: bool = False
    timeout_seconds: int = Field(default=90, ge=5, le=300)
    concurrency: int = Field(default=2, ge=1, le=8)
    max_attempts: int = Field(default=3, ge=1, le=5)
    refinement_rounds: int = Field(default=2, ge=1, le=3)
    candidate_limit: int = Field(default=12, ge=1, le=30)
    context_window: int = Field(default=131072, ge=8192, le=16777216)
    max_output_tokens: int = Field(default=4000, ge=1000, le=1048576)
    temperature: float = Field(default=0.3, ge=0, le=2)
    minimum_score: int = Field(default=4, ge=3, le=5)
    minimum_evidence_score: int = Field(default=3, ge=3, le=5)
    response_format: Literal["json_object", "json_schema", "none"] = "json_object"

    @field_validator("base_url")
    @classmethod
    def valid_url(cls, value):
        url = urlsplit(value)
        if (
            url.scheme not in {"http", "https"}
            or not url.hostname
            or url.username
            or url.password
            or url.query
            or url.fragment
        ):
            raise ValueError("base_url 必须是无凭据、查询参数的 HTTP(S) API 地址")
        return value.rstrip("/")


class ConfigUpdate(StrictModel):
    yaml: str = Field(max_length=16000)
    api_key: str | None = Field(default=None, max_length=4000)
    clear_api_key: bool = False


class ConnectionProbe(StrictModel):
    ok: Literal[True]


class Content(StrictModel):
    title: str = Field(min_length=1, max_length=120)
    problem: str = Field(min_length=1, max_length=4000)
    solution: str = Field(min_length=1, max_length=8000)
    tags: list[str] = Field(max_length=12)


class Draft(StrictModel):
    action: Literal["refine", "merge", "reject"]
    content: Content | None
    merge_ids: list[str] = Field(max_length=30)
    rationale: str = Field(min_length=1, max_length=2000)
    changes: list[str] = Field(max_length=20)


class GuidanceContent(Content):
    problem: str = Field(min_length=1, max_length=200)
    solution: str = Field(min_length=1, max_length=350)


class GuidanceDraft(Draft):
    action: Literal["refine", "merge", "split", "reject"]
    content: GuidanceContent | None
    split_contents: list[GuidanceContent] = Field(default_factory=list, max_length=2)


class Scores(StrictModel):
    generality: int = Field(ge=0, le=5)
    correctness: int = Field(ge=0, le=5)
    usefulness: int = Field(ge=0, le=5)
    actionability: int = Field(ge=0, le=5)
    evidence: int = Field(ge=0, le=5)


class LegacyCritique(StrictModel):
    """The v1/v2 verdict, retained for reading historical rejection audits."""

    acceptable: bool
    salvageable: bool
    scores: Scores
    question_specific: bool
    trivial: bool
    unsupported_claims: bool
    lost_preconditions: bool
    conflicting: bool
    secret_leak: bool
    rationale: str = Field(min_length=1, max_length=3000)
    improvements: list[str] = Field(max_length=20)

    def blockers(self, minimum, minimum_evidence=3):
        reasons = []
        if not self.acceptable:
            reasons.append("复核未认可最终稿")
        labels = {
            "generality": "通用性",
            "correctness": "正确性",
            "usefulness": "实用性",
            "actionability": "可操作性",
            "evidence": "证据支持",
        }
        for key, score in self.scores.model_dump().items():
            threshold = minimum_evidence if key == "evidence" else minimum
            if score < threshold:
                reasons.append(f"{labels[key]} {score} 分，最低 {threshold} 分")
        for key, label in {
            "question_specific": "题目专属信息",
            "trivial": "常识堆砌",
            "unsupported_claims": "无依据结论",
            "lost_preconditions": "必要条件丢失",
            "conflicting": "合并冲突",
            "secret_leak": "隐私泄漏",
        }.items():
            if getattr(self, key):
                reasons.append(label)
        return reasons

    def passes(self, minimum, minimum_evidence=3):
        return not self.blockers(minimum, minimum_evidence)


class TransferAssessment(StrictModel):
    case_independent: bool
    transferable: bool
    strategy_focused: bool
    mechanism: str = Field(max_length=1000)
    applicability: str = Field(max_length=1000)
    validation: str = Field(max_length=1000)
    alternative_application: str = Field(max_length=1000)


class ResponseCheck(StrictModel):
    text: str = Field(min_length=1, max_length=2000)
    origin: Literal["software", "custom", "unknown"]
    software: str = Field(max_length=300)
    source_basis: str = Field(max_length=1500)
    meaning: str = Field(min_length=1, max_length=1500)


def normalized_literal(value):
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value)).strip().casefold()


def response_literals(value):
    literals = [normalized_literal(value)]

    def collect(data):
        if isinstance(data, str):
            literal = normalized_literal(data)
            if literal:
                literals.append(literal)
        elif isinstance(data, dict):
            for part in data.values():
                collect(part)
        elif isinstance(data, list):
            for part in data:
                collect(part)

    try:
        collect(json.loads(value))
    except (ValueError, RecursionError):
        pass
    return literals


class Critique(LegacyCritique):
    transfer: TransferAssessment
    custom_responses_abstracted: bool
    response_checks: list[ResponseCheck] = Field(max_length=80)

    def strategy_blockers(self, content):
        reasons = []
        if not self.transfer.strategy_focused:
            reasons.append("仍是具体操作流程，未提炼为场景与思路启发")
        if (
            content is not None
            and len(re.findall(r"第[一二三四五六七八九十百\d]+步", content.solution)) >= 2
        ):
            reasons.append("正文仍按连续步骤组织，需聚焦一条判断思路")
        return reasons

    def response_blockers(self, content):
        reasons = []
        if not self.custom_responses_abstracted:
            reasons.append("题目自定义返回信息未完成语义提炼")
        if content is None:
            return reasons
        text = normalized_literal(
            "\n".join([content.title, content.problem, content.solution, *content.tags])
        )
        for check in self.response_checks:
            literals = response_literals(check.text)
            if not literals[0]:
                reasons.append("返回信息检查缺少有效原文")
            elif any(literal in text for literal in literals):
                if check.origin != "software":
                    reasons.append("仍直接引用题目自定义或来源不明的返回信息")
                elif not check.software.strip() or not check.source_basis.strip():
                    reasons.append("保留的软件报错缺少软件名称或来源依据")
        return list(dict.fromkeys(reasons))

    def blockers(self, minimum, minimum_evidence=3, *, content=None):
        reasons = super().blockers(minimum, minimum_evidence)
        reasons.extend(self.response_blockers(content))
        reasons.extend(self.strategy_blockers(content))
        if not self.transfer.case_independent:
            reasons.append("仍依赖原题场景或解题过程")
        if not self.transfer.transferable:
            reasons.append("未提炼出可迁移方法")
        for field, label in {
            "mechanism": "通用机制",
            "applicability": "适用条件",
            "validation": "验证方法",
            "alternative_application": "其他任务中的适用说明",
        }.items():
            if not getattr(self.transfer, field).strip():
                reasons.append(f"缺少{label}")
        return reasons

    def passes(self, minimum, minimum_evidence=3, *, content=None):
        return not self.blockers(minimum, minimum_evidence, content=content)
