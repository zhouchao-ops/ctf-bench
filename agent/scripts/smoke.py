"""Real Streamable HTTP smoke test against the running container."""

import asyncio
import os

from dotenv import load_dotenv
from fastmcp import Client

load_dotenv()


async def main():
    url = os.environ.get("KALI_PUBLIC_URL", "http://localhost:8765") + "/mcp"
    async with Client(url, auth=os.environ["KALI_MCP_TOKEN"]) as client:
        tools = await client.list_tools()
        assert any(tool.name == "workspace_list" for tool in tools)
        result = await client.call_tool("workspace_list", {})
        assert not result.is_error
        assert result.structured_content["status"] == "success"
        print(f"MCP connected: {len(tools)} tools; workspace_list succeeded")


asyncio.run(main())
