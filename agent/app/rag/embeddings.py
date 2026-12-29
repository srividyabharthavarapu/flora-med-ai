"""CPU embeddings via fastembed.

DeepSeek has no embeddings endpoint, so we embed locally. fastembed is an
ONNX-based, CPU-friendly library (no torch), which keeps the container image
small enough to run on a free-tier node group.
"""
from __future__ import annotations

import logging
from functools import lru_cache

from fastembed import TextEmbedding

from ..config import get_settings

logger = logging.getLogger(__name__)


@lru_cache
def _model() -> TextEmbedding:
    s = get_settings()
    logger.info("Loading embedding model %s", s.embedding_model)
    return TextEmbedding(model_name=s.embedding_model)


def embed_documents(texts: list[str]) -> list[list[float]]:
    return [vec.tolist() for vec in _model().embed(texts)]


def embed_query(text: str) -> list[float]:
    return next(iter(_model().query_embed([text]))).tolist()
