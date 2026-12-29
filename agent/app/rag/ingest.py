"""Document chunking + ingestion helpers."""
from __future__ import annotations

import re

from . import vectorstore


def chunk_text(text: str, chunk_size: int = 800, overlap: int = 120) -> list[str]:
    """Split text into overlapping chunks on sentence-ish boundaries."""
    text = re.sub(r"\s+", " ", text).strip()
    if not text:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        # try not to cut mid-sentence
        if end < len(text):
            dot = text.rfind(". ", start, end)
            if dot > start + chunk_size // 2:
                end = dot + 1
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        start = end - overlap
    return [c for c in chunks if c]


async def ingest_document(source: str, text: str) -> int:
    chunks = chunk_text(text)
    return await vectorstore.add_documents(source, chunks)
