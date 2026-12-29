"""pgvector-backed vector store on Amazon RDS Postgres.

Uses an async SQLAlchemy engine. The `documents` table stores the chunk text,
its source, and a pgvector embedding column. Similarity search uses cosine
distance (`<=>`).
"""
from __future__ import annotations

import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from ..config import get_settings
from .embeddings import embed_documents, embed_query

logger = logging.getLogger(__name__)

_engine: AsyncEngine | None = None
_IVFFLAT_LISTS = 100


def get_engine() -> AsyncEngine:
    global _engine
    if _engine is None:
        s = get_settings()
        _engine = create_async_engine(s.database_url, pool_pre_ping=True, pool_size=5, max_overflow=5)
    return _engine


async def init_schema() -> None:
    """Create the extension and table if they do not exist (idempotent)."""
    s = get_settings()
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.execute(
            text(
                f"""
                CREATE TABLE IF NOT EXISTS documents (
                    id BIGSERIAL PRIMARY KEY,
                    source TEXT NOT NULL,
                    chunk_index INT NOT NULL,
                    content TEXT NOT NULL,
                    embedding vector({s.embedding_dim}) NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
                )
                """
            )
        )
        # IVFFlat index for fast ANN search (cosine).
        await conn.execute(
            text(
                "CREATE INDEX IF NOT EXISTS documents_embedding_idx "
                f"ON documents USING ivfflat (embedding vector_cosine_ops) WITH (lists = {_IVFFLAT_LISTS})"
            )
        )
    logger.info("pgvector schema ready")


async def add_documents(source: str, chunks: list[str]) -> int:
    if not chunks:
        return 0
    vectors = embed_documents(chunks)
    engine = get_engine()
    async with engine.begin() as conn:
        for idx, (chunk, vec) in enumerate(zip(chunks, vectors)):
            await conn.execute(
                text(
                    "INSERT INTO documents (source, chunk_index, content, embedding) "
                    "VALUES (:source, :idx, :content, :embedding)"
                ),
                {"source": source, "idx": idx, "content": chunk, "embedding": str(vec)},
            )
    return len(chunks)


async def similarity_search(query: str, top_k: int) -> list[dict]:
    vec = embed_query(query)
    engine = get_engine()
    async with engine.begin() as conn:
        # Probe every list so small corpora don't return an empty approximate search.
        await conn.execute(text(f"SET LOCAL ivfflat.probes = {_IVFFLAT_LISTS}"))
        result = await conn.execute(
            text(
                "SELECT source, content, 1 - (embedding <=> :q) AS score "
                "FROM documents ORDER BY embedding <=> :q LIMIT :k"
            ),
            {"q": str(vec), "k": top_k},
        )
        rows = result.mappings().all()
    return [{"source": r["source"], "content": r["content"], "score": float(r["score"])} for r in rows]


async def healthcheck() -> bool:
    try:
        engine = get_engine()
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return True
    except Exception as exc:  # noqa: BLE001
        logger.error("DB healthcheck failed: %s", exc)
        return False
