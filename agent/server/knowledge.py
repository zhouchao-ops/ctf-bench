"""Knowledge boundary: provider implementations stay outside the MCP/API layers."""

import asyncio
from typing import Any, Protocol

from pydantic import BaseModel, Field

from server.store import Store


class Document(BaseModel):
    id: str
    text: str
    score: float | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class KnowledgeAdapter(Protocol):
    async def search(self, query: str, limit: int, config: dict[str, Any]) -> list[Document]: ...


class Knowledge:
    def __init__(self, store: Store):
        self.store = store
        self.adapters: dict[str, KnowledgeAdapter] = {}

    def register(self, name: str, adapter: KnowledgeAdapter):
        self.adapters[name] = adapter

    async def sources(self):
        return [
            dict(source, available=source["adapter"] in self.adapters)
            for source in await self.store.entities("knowledge")
        ]

    async def search(self, source_id: str, query: str, limit: int = 5) -> list[Document]:
        if not query.strip() or len(query) > 4000 or not 1 <= limit <= 50:
            raise ValueError("检索参数无效")
        source = next((s for s in await self.sources() if s["id"] == source_id), None)
        if not source:
            raise ValueError("知识库不存在")
        if not source["available"]:
            raise ValueError(f"适配器 {source['adapter']} 尚未接入")
        if not source["enabled"]:
            raise ValueError("知识库已停用")
        async with asyncio.timeout(30):
            return (await self.adapters[source["adapter"]].search(query, limit, source["config"]))[
                :limit
            ]
