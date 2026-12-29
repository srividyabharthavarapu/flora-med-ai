"""FastAPI entrypoint for the Flora Medica agent."""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from starlette.responses import Response

from .agent import Agent
from .auth import verify_request
from .config import get_settings
from .llm import DeepSeekClient
from .mcp.client import MCPToolRegistry
from .mcp.server import mcp_app
from .observability import CHAT_LATENCY, CHAT_REQUESTS, setup_logging, setup_tracing
from .rag import ingest, vectorstore
from .schemas import ChatRequest, ChatResponse, IngestRequest, IngestResponse

logger = logging.getLogger(__name__)

state: dict = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    s = get_settings()
    logger.info("Starting %s (env=%s)", s.app_name, s.environment)

    await vectorstore.init_schema()

    llm = DeepSeekClient()
    tools = MCPToolRegistry()
    await tools.connect()

    state["llm"] = llm
    state["tools"] = tools
    state["agent"] = Agent(llm, tools)

    yield

    await tools.aclose()
    await llm.aclose()


app = FastAPI(title="Flora Medica Agent", version="0.1.0", lifespan=lifespan)

# Mount the agent's own MCP server so external MCP clients can query the KB.
app.mount("/mcp", mcp_app)

# Tracing must be set up after the app (and mounts) are defined.
setup_tracing(app)


@app.get("/", include_in_schema=False)
async def home() -> FileResponse:
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/healthz")
async def healthz() -> dict:
    """Liveness: process is up."""
    return {"status": "ok"}


@app.get("/readyz")
async def readyz() -> JSONResponse:
    """Readiness: dependencies reachable."""
    db_ok = await vectorstore.healthcheck()
    status = "ok" if db_ok else "degraded"
    code = 200 if db_ok else 503
    return JSONResponse({"status": status, "database": db_ok}, status_code=code)


@app.get("/metrics")
async def metrics() -> Response:
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/v1/chat", response_model=ChatResponse)
async def chat(req: ChatRequest, request: Request, claims: dict = Depends(verify_request)) -> ChatResponse:
    start = time.perf_counter()
    try:
        logger.info("chat request from sub=%s", claims.get("sub"))
        resp = await state["agent"].chat(req)
        CHAT_REQUESTS.labels(status="ok").inc()
        return resp
    except Exception:
        CHAT_REQUESTS.labels(status="error").inc()
        raise
    finally:
        CHAT_LATENCY.observe(time.perf_counter() - start)


@app.post("/v1/ingest", response_model=IngestResponse)
async def ingest_doc(req: IngestRequest, claims: dict = Depends(verify_request)) -> IngestResponse:
    n = await ingest.ingest_document(req.source, req.text)
    logger.info("ingested %d chunks from %s", n, req.source)
    return IngestResponse(source=req.source, chunks_indexed=n)
