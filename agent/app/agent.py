"""Agent orchestration: RAG grounding + MCP tool use + DeepSeek reasoning."""
from __future__ import annotations

import json
import logging
import time

from .config import get_settings
from .llm import DeepSeekClient
from .mcp.client import MCPToolRegistry
from .observability import LLM_LATENCY, RAG_HITS, TOOL_CALLS, get_tracer
from .rag import vectorstore
from .schemas import ChatRequest, ChatResponse, Citation

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "You are Flora Medica, an assistant for a flower-based (herbal/floral) medicine app. "
    "Answer using the provided CONTEXT passages from the curated knowledge base whenever possible, "
    "and cite the sources you used. If the context does not contain the answer, say so plainly. "
    "You are not a substitute for a licensed medical professional; include a brief safety note when "
    "a user asks about dosage, pregnancy, children, drug interactions, or serious conditions."
)

MAX_TOOL_ROUNDS = 3


class Agent:
    def __init__(self, llm: DeepSeekClient, tools: MCPToolRegistry) -> None:
        self._llm = llm
        self._tools = tools

    async def _retrieve(self, query: str) -> list[dict]:
        s = get_settings()
        hits = await vectorstore.similarity_search(query, top_k=s.rag_top_k)
        RAG_HITS.observe(len(hits))
        return hits

    @staticmethod
    def _build_context(hits: list[dict]) -> str:
        if not hits:
            return "(no relevant passages found)"
        blocks = [f"[source: {h['source']} | score={h['score']:.3f}]\n{h['content']}" for h in hits]
        return "\n\n".join(blocks)

    async def chat(self, req: ChatRequest) -> ChatResponse:
        tracer = get_tracer()
        with tracer.start_as_current_span("agent.chat"):
            user_query = req.messages[-1].content
            citations: list[Citation] = []
            messages = [{"role": "system", "content": SYSTEM_PROMPT}]

            if req.use_rag:
                with tracer.start_as_current_span("agent.retrieve"):
                    hits = await self._retrieve(user_query)
                citations = [
                    Citation(source=h["source"], score=h["score"], snippet=h["content"][:240])
                    for h in hits
                ]
                context = self._build_context(hits)
                messages.append({"role": "system", "content": f"CONTEXT:\n{context}"})

            for m in req.messages:
                messages.append({"role": m.role, "content": m.content})

            tool_schemas = self._tools.tool_schemas() if req.use_tools else []
            tools_used: list[str] = []

            for _ in range(MAX_TOOL_ROUNDS):
                start = time.perf_counter()
                with tracer.start_as_current_span("agent.llm"):
                    msg = await self._llm.chat(messages, tools=tool_schemas or None)
                LLM_LATENCY.observe(time.perf_counter() - start)

                tool_calls = getattr(msg, "tool_calls", None)
                if not tool_calls:
                    return ChatResponse(
                        answer=msg.content or "",
                        citations=citations,
                        tools_used=tools_used,
                        model=self._llm.model,
                    )

                # Execute each requested tool and feed results back.
                messages.append(
                    {
                        "role": "assistant",
                        "content": msg.content or "",
                        "tool_calls": [tc.model_dump() for tc in tool_calls],
                    }
                )
                for tc in tool_calls:
                    name = tc.function.name
                    try:
                        args = json.loads(tc.function.arguments or "{}")
                    except json.JSONDecodeError:
                        args = {}
                    with tracer.start_as_current_span(f"tool.{name}"):
                        result = await self._tools.call_tool(name, args)
                    TOOL_CALLS.labels(tool=name).inc()
                    tools_used.append(name)
                    messages.append({"role": "tool", "tool_call_id": tc.id, "content": result})

            # Ran out of tool rounds; ask for a final answer without tools.
            final = await self._llm.chat(messages)
            return ChatResponse(
                answer=final.content or "",
                citations=citations,
                tools_used=tools_used,
                model=self._llm.model,
            )
