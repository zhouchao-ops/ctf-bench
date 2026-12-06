from pathlib import Path

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="KALI_", env_file=".env", extra="ignore")

    mcp_token: str = Field(min_length=24)
    admin_token: str | None = Field(default=None, min_length=24)
    worker_token: str | None = Field(default=None, min_length=24)
    console_no_auth: bool = True
    claude_enabled: bool = False
    claude_command: str = "claude"
    agent_service_url: str = "http://localhost:8765"
    claude_skills_dir: Path = Path("integrations/claude/skills")
    auto_publish_tools: list[str] = Field(default_factory=list)
    evaluation_attempts: int = Field(default=3, ge=1, le=5)
    evaluation_lease_seconds: int = Field(default=900, ge=900, le=3600)
    data_dir: Path = Path("data")
    workspace_dir: Path = Path("workspace")
    tools_file: Path = Path("config/tools.yaml")
    web_dir: Path = Path("web/dist")
    public_url: str = "http://localhost:8765"
    concurrency: int = Field(default=4, ge=1, le=32)
    queue_limit: int = Field(default=128, ge=0, le=4096)
    task_ttl: int = Field(default=86400, ge=300)
    output_limit: int = Field(default=65536, ge=1024, le=1048576)
    log_limit: int = Field(default=16777216, ge=1048576, le=268435456)
    mcp_wait_seconds: float = Field(default=3, ge=0, le=10)
    history_limit: int = Field(default=2000, ge=100)

    @field_validator("admin_token", "worker_token", mode="before")
    @classmethod
    def optional_token(cls, value):
        return value or None

    @model_validator(mode="after")
    def separate_credentials(self):
        tokens = [value for value in (self.mcp_token, self.admin_token, self.worker_token) if value]
        if len(tokens) != len(set(tokens)):
            raise ValueError("MCP、管理面板、Worker 必须使用不同令牌")
        return self
