"""Observability: structured logging, Prometheus metrics, OpenTelemetry traces.

- Metrics are exposed at /metrics (scraped by Prometheus via a ServiceMonitor).
- Traces are exported over OTLP/gRPC to the in-cluster OpenTelemetry Collector,
  which fans out to Tempo/Jaeger (and Prometheus for span metrics).
- FastAPI, HTTPX and SQLAlchemy are auto-instrumented.
"""
from __future__ import annotations

import logging
import sys

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.grpc.trace_exporter import OTLPSpanExporter
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
from opentelemetry.sdk.resources import SERVICE_NAME, Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from prometheus_client import Counter, Histogram

from .config import get_settings

# --- Prometheus metrics ---
CHAT_REQUESTS = Counter(
    "flora_chat_requests_total", "Total chat requests", ["status"]
)
CHAT_LATENCY = Histogram(
    "flora_chat_latency_seconds", "End-to-end chat latency", buckets=(0.5, 1, 2, 5, 10, 20, 30)
)
LLM_LATENCY = Histogram(
    "flora_llm_latency_seconds", "DeepSeek call latency", buckets=(0.25, 0.5, 1, 2, 5, 10)
)
RAG_HITS = Histogram(
    "flora_rag_hits", "Number of RAG passages retrieved", buckets=(0, 1, 2, 4, 8)
)
TOOL_CALLS = Counter("flora_tool_calls_total", "MCP tool calls", ["tool"])


def setup_logging() -> None:
    s = get_settings()
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        logging.Formatter('{"ts":"%(asctime)s","level":"%(levelname)s","logger":"%(name)s","msg":"%(message)s"}')
    )
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(s.log_level.upper())


def setup_tracing(app) -> None:
    s = get_settings()
    resource = Resource.create({SERVICE_NAME: s.otel_service_name, "deployment.environment": s.environment})
    provider = TracerProvider(resource=resource)
    provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=s.otel_exporter_otlp_endpoint, insecure=True))
    )
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app)
    HTTPXClientInstrumentor().instrument()
    SQLAlchemyInstrumentor().instrument(enable_commenter=True)


def get_tracer():
    return trace.get_tracer(get_settings().otel_service_name)
