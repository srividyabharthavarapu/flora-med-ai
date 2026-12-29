"""MCP client: discovers tools from remote MCP servers and exposes them to the LLM.

Each configured MCP server (streamable-HTTP transport) is queried for its tool
list. Tools are converted into OpenAI/DeepSeek `tools` function schemas so the
model can call them. When the model emits a tool_call, `call_tool` routes it to
the owning server.
"""
from __future__ import annotations

import logging
from contextlib import AsyncExitStack
from typing import Any

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from ..config import get_settings

logger = logging.getLogger(__name__)


class MCPToolRegistry:
    """Connects to configured MCP servers and aggregates their tools."""

    def __init__(self) -> None:
        self._stack = AsyncExitStack()
        self._sessions: dict[str, ClientSession] = {}
        # tool name -> server url
        self._routes: dict[str, str] = {}
        self._schemas: list[dict[str, Any]] = []

    async def connect(self) -> None:
        s = get_settings()
        if not s.mcp_enabled:
            logger.info("MCP disabled; skipping connect")
            return
        for url in s.mcp_urls:
            try:
                read, write, _ = await self._stack.enter_async_context(streamablehttp_client(url))
                session = await self._stack.enter_async_context(ClientSession(read, write))
                await session.initialize()
                self._sessions[url] = session
                tools = await session.list_tools()
                for tool in tools.tools:
                    self._routes[tool.name] = url
                    self._schemas.append(
                        {
                            "type": "function",
                            "function": {
                                "name": tool.name,
                                "description": tool.description or "",
                                "parameters": tool.inputSchema or {"type": "object", "properties": {}},
                            },
                        }
                    )
                logger.info("Connected MCP server %s with %d tools", url, len(tools.tools))
            except Exception as exc:  # noqa: BLE001
                logger.error("Failed to connect MCP server %s: %s", url, exc)

    def tool_schemas(self) -> list[dict[str, Any]]:
        return self._schemas

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> str:
        url = self._routes.get(name)
        if url is None:
            return f"error: unknown tool '{name}'"
        session = self._sessions[url]
        result = await session.call_tool(name, arguments)
        parts: list[str] = []
        for content in result.content:
            text = getattr(content, "text", None)
            if text:
                parts.append(text)
        return "\n".join(parts) if parts else "(tool returned no text content)"

    async def aclose(self) -> None:
        await self._stack.aclose()
