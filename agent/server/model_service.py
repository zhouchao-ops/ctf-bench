"""Private, restart-free provider settings shared by the agent gateway."""

import hashlib
import json
import os
import re
import secrets
import shlex
import tempfile
import time
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import Field, SecretStr, ValidationError, field_validator, model_validator

from server.evolution_models import StrictModel


def api_url(base, protocol, resource):
    base = base.rstrip("/")
    # Accept service roots, /v1 roots, and a pasted complete inference URL.
    for suffix in ("/chat/completions", "/messages/count_tokens", "/messages", "/models"):
        if base.endswith(suffix):
            base = base[: -len(suffix)]
            break
    if (protocol == "anthropic" and not base.endswith("/v1")) or not urlsplit(base).path:
        base += "/v1"
    return base + "/" + resource


def provider_headers(config):
    key = config.api_key.get_secret_value()
    if config.protocol == "anthropic":
        return {
            "x-api-key": key,
            "Authorization": f"Bearer {key}",
            "anthropic-version": "2023-06-01",
        }
    return {"Authorization": f"Bearer {key}"}


class ModelConfig(StrictModel):
    protocol: Literal["anthropic", "openai"] = "anthropic"
    base_url: str = Field(default="https://api.anthropic.com", max_length=2000)
    model: str = Field(default="", max_length=200)
    api_key: SecretStr = Field(default=SecretStr(""), max_length=4000)
    context_window: int = Field(default=128000, ge=16384, le=2000000)
    compact_percent: int = Field(default=70, ge=30, le=85)
    max_output_tokens: int = Field(default=4096, ge=512, le=64000)
    token_parameter: Literal["max_tokens", "max_completion_tokens"] = "max_tokens"

    @field_validator("base_url")
    @classmethod
    def valid_url(cls, value):
        value = value.strip().rstrip("/")
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"https", "http"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.query
            or parsed.fragment
            or any(c.isspace() for c in value)
        ):
            raise ValueError("API 地址须为不含凭据及查询参数的 HTTP(S) 地址")
        return value

    @field_validator("model")
    @classmethod
    def valid_model(cls, value):
        return re.sub(r"\[1m\]$", "", value.strip(), flags=re.I)

    @model_validator(mode="after")
    def budget(self):
        if self.max_output_tokens >= self.context_window // 2:
            raise ValueError("输出上限须小于上下文容量的一半")
        return self


class ModelUpdate(ModelConfig):
    api_key: SecretStr = Field(default=SecretStr(""), max_length=4000)
    clear_api_key: bool = False
    env_text: SecretStr = Field(default=SecretStr(""), max_length=16000)


class EnvImport(StrictModel):
    env_text: SecretStr = Field(max_length=16000)


ENV_FIELDS = {
    "ANTHROPIC_API_KEY": "api_key",
    "ANTHROPIC_AUTH_TOKEN": "api_key",
    "ANTHROPIC_BASE_URL": "base_url",
    "ANTHROPIC_MODEL": "model",
    "OPENAI_API_KEY": "api_key",
    "OPENAI_BASE_URL": "base_url",
    "OPENAI_MODEL": "model",
    "CLAUDE_CODE_MAX_CONTEXT_TOKENS": "context_window",
    "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": "compact_percent",
    "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "max_output_tokens",
}


def parse_env(text):
    """Parse only literal assignments. Never evaluate a shell or expand variables."""
    values, protocols = {}, set()
    try:
        for line in text.replace("\\\n", " ").splitlines():
            words = shlex.split(line, comments=True)
            for word in words:
                if word == "export":
                    continue
                if "=" not in word or any(c in word for c in ("$", "`", ";", "|", "&")):
                    raise ValueError()
                key, value = word.split("=", 1)
                if key not in ENV_FIELDS or not value:
                    raise ValueError()
                values[ENV_FIELDS[key]] = value
                if key.startswith(("ANTHROPIC_", "OPENAI_")):
                    protocols.add("openai" if key.startswith("OPENAI_") else "anthropic")
        if not values or len(protocols) > 1:
            raise ValueError()
    except ValueError:
        raise ValueError(
            "仅支持模型环境变量赋值，可带 export；请移除函数、命令及变量引用"
        ) from None
    if protocols:
        values["protocol"] = protocols.pop()
    if "[1m]" in values.get("model", "").lower() and "context_window" not in values:
        values["context_window"] = 1000000
    return values


class ModelService:
    def __init__(self, settings):
        self.settings = settings
        self.path = settings.data_dir / "model-service.json"
        self.config = ModelConfig()
        self.error = None
        self.sessions = {}
        self.client = None

    async def open(self):
        self.client = httpx.AsyncClient(
            timeout=httpx.Timeout(180, connect=15), follow_redirects=False
        )
        try:
            if self.path.exists():
                self.config = ModelConfig.model_validate_json(self.path.read_text())
                self.path.chmod(0o600)
            else:
                # One-time migration only; a saved empty key must not revive an old env key.
                key = os.getenv("ANTHROPIC_AUTH_TOKEN") or os.getenv("ANTHROPIC_API_KEY")
                protocol = "anthropic"
                if not key:
                    key, protocol = os.getenv("OPENAI_API_KEY"), "openai"
                if key:
                    prefix = protocol.upper()
                    raw_model = os.getenv(prefix + "_MODEL", "")
                    self.config = ModelConfig(
                        protocol=protocol,
                        api_key=key,
                        model=raw_model,
                        base_url=os.getenv(prefix + "_BASE_URL")
                        or (
                            "https://api.anthropic.com"
                            if protocol == "anthropic"
                            else "https://api.openai.com/v1"
                        ),
                        context_window=1000000 if "[1m]" in raw_model.lower() else 128000,
                        token_parameter="max_completion_tokens"
                        if protocol == "openai"
                        else "max_tokens",
                    )
                    self.persist(self.config)
        except (OSError, ValueError):
            self.error = "模型配置读取失败，请在设置中重新保存"

    async def close(self):
        if self.client:
            await self.client.aclose()

    @property
    def ready(self):
        return bool(self.config.api_key.get_secret_value() and self.config.model and not self.error)

    def public(self):
        return {
            **self.config.model_dump(exclude={"api_key"}),
            "has_api_key": bool(self.config.api_key.get_secret_value()),
            "ready": self.ready,
            "error": self.error,
        }

    def resolve(self, body, *, require_model=True):
        raw = body.model_dump(exclude={"clear_api_key", "env_text"})
        key = body.api_key.get_secret_value()
        raw["api_key"] = "" if body.clear_api_key else key or self.config.api_key.get_secret_value()
        imported = body.env_text.get_secret_value()
        if imported.strip():
            imported_values = parse_env(imported)
            if not key and not body.clear_api_key and imported_values.get("api_key"):
                raw["api_key"] = imported_values["api_key"]
        try:
            config = ModelConfig.model_validate(raw)
        except ValidationError:
            raise ValueError("模型配置无效，请检查地址、模型名和上下文参数") from None
        if require_model and not config.model:
            raise ValueError("请填写模型名称")
        # Never send a saved secret to a newly typed provider by accident.
        if config.base_url != self.config.base_url or config.protocol != self.config.protocol:
            if not key and not (imported and "api_key" in parse_env(imported)):
                config.api_key = SecretStr("")
        return config

    def persist(self, config):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, filename = tempfile.mkstemp(prefix=".model-service-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w") as output:
                data = config.model_dump(mode="json")
                data["api_key"] = config.api_key.get_secret_value()
                json.dump(data, output, ensure_ascii=False, indent=2)
                output.flush()
                os.fsync(output.fileno())
            os.replace(filename, self.path)
        finally:
            if os.path.exists(filename):
                os.unlink(filename)
        self.config, self.error = config, None

    def register(self, model=""):
        token = secrets.token_urlsafe(32)
        self.sessions[token] = self.config.model_copy(deep=True)
        if model:
            self.sessions[token].model = re.sub(r"\[1m\]$", "", model, flags=re.I)
        return token

    def fingerprint(self, model=""):
        scope = [self.config.protocol, self.config.base_url, model or self.config.model]
        return hashlib.sha256(json.dumps(scope).encode()).hexdigest()[:24]

    def runtime_env(self, token):
        config = self.sessions[token]
        model = config.model
        # Explicit rolling window avoids waiting for an assumed 1M boundary.
        return {
            "ANTHROPIC_BASE_URL": self.settings.agent_service_url.rstrip("/") + "/model-gateway",
            "ANTHROPIC_API_KEY": token,
            "ANTHROPIC_MODEL": model,
            "ANTHROPIC_DEFAULT_OPUS_MODEL": model,
            "ANTHROPIC_DEFAULT_SONNET_MODEL": model,
            "ANTHROPIC_DEFAULT_HAIKU_MODEL": model,
            "ANTHROPIC_SMALL_FAST_MODEL": model,
            "CLAUDE_CODE_MAX_CONTEXT_TOKENS": str(config.context_window),
            "CLAUDE_CODE_AUTO_COMPACT_WINDOW": str(min(config.context_window, 128000)),
            "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE": str(config.compact_percent),
            "CLAUDE_CODE_MAX_OUTPUT_TOKENS": str(config.max_output_tokens),
            "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
            "CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS": "1",
        }

    async def probe(self, config, *, models=False):
        if not config.api_key.get_secret_value():
            raise ValueError("请填写 API Key")
        started = time.monotonic()
        resource = (
            "models"
            if models
            else ("messages" if config.protocol == "anthropic" else "chat/completions")
        )
        payload = {"model": config.model, "messages": [{"role": "user", "content": "Reply OK."}]}
        payload["max_tokens" if config.protocol == "anthropic" else config.token_parameter] = 128
        try:
            async with self.client.stream(
                "GET" if models else "POST",
                api_url(config.base_url, config.protocol, resource),
                headers=provider_headers(config),
                json=None if models else payload,
                timeout=30,
            ) as response:
                if response.status_code >= 300:
                    raise HTTPException(
                        502, f"模型服务 HTTP {response.status_code}，请检查地址、Key 和模型权限"
                    )
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 2_000_000:
                        raise ValueError("模型服务响应过大")
            result = json.loads(data)
            if models:
                items = result.get("data", [])
                ids = sorted(
                    {x["id"] for x in items if isinstance(x, dict) and isinstance(x.get("id"), str)}
                )
                return {"models": ids[:1000]}
            if not result.get("content" if config.protocol == "anthropic" else "choices"):
                raise ValueError("模型服务未返回有效内容")
            return {"ok": True, "latency_ms": round((time.monotonic() - started) * 1000)}
        except httpx.HTTPError:
            raise HTTPException(
                502, "模型服务连接失败或超时，请检查 API 地址和服务器网络"
            ) from None
        except (KeyError, TypeError, AttributeError, json.JSONDecodeError):
            raise HTTPException(502, "模型服务返回格式不兼容") from None


def router(service, tasks):
    api = APIRouter(prefix="/api/model-service")

    @api.get("/config")
    async def config():
        return service.public()

    @api.put("/config")
    async def configure(body: ModelUpdate):
        config = service.resolve(body)
        async with tasks.lock:
            if any(
                x["status"] in {"queued", "running"}
                for x in await tasks.store.entities("claude_task")
            ):
                raise HTTPException(409, "请先结束或取消当前任务，再切换模型配置")
            service.persist(config)
        return service.public()

    @api.post("/import")
    async def import_env(body: EnvImport):
        values = parse_env(body.env_text.get_secret_value())
        has_key = bool(values.pop("api_key", None))
        return {"fields": values, "has_imported_key": has_key}

    @api.post("/test")
    async def test(body: ModelUpdate):
        return await service.probe(service.resolve(body))

    @api.post("/models")
    async def models(body: ModelUpdate):
        return await service.probe(service.resolve(body, require_model=False), models=True)

    return api
