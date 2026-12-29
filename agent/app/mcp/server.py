"""Expose the agent's own RAG knowledge base as an MCP server.

This lets other MCP-aware clients (e.g. Cursor, Claude Desktop, another agent)
query the flower-medicine knowledge base as a standard MCP tool. Mounted at
`/mcp` on the FastAPI app.
"""
from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from ..rag import vectorstore

mcp = FastMCP("flora-medica")


@mcp.tool()
async def search_flower_remedies(query: str, top_k: int = 4) -> str:
    """Search the flower-based medicine knowledge base and return matching passages."""
    hits = await vectorstore.similarity_search(query, top_k=top_k)
    if not hits:
        return "No matching passages found."
    lines = []
    for h in hits:
        lines.append(f"[{h['source']} | score={h['score']:.3f}] {h['content']}")
    return "\n\n".join(lines)


# Streamable-HTTP ASGI app to mount on the main FastAPI instance.
mcp_app = mcp.streamable_http_app()
