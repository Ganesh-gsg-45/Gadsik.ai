"""
Vector-store adapter controlled by env flags:
  - VECTOR_STORE_BACKEND=chroma|pgvector  (default: "chroma")
  - VECTOR_STORE_DUAL_WRITE=true|false    (default: false)

Enables safe dual-write rollout and instant rollback during the
ChromaDB -> Supabase pgvector migration without touching callers.
"""

from __future__ import annotations

import logging
from typing import Any

from ..config import settings
from . import chroma_store, pgvector_store

logger = logging.getLogger(__name__)


def active_backend() -> str:
    return "pgvector" if settings.VECTOR_STORE_BACKEND == "pgvector" else "chroma"


def store_document_chunks(
    document_id: str,
    user_id: str,
    chunks: list[dict[str, Any]],
    embeddings: list[list[float]],
) -> int:
    """Stores chunks in the active backend (and optionally dual-writes to pgvector/chroma)."""
    backend = active_backend()
    if backend == "pgvector":
        count = pgvector_store.upsert_chunks(document_id, user_id, chunks, embeddings)
        if settings.VECTOR_STORE_DUAL_WRITE:
            try:
                chroma_store.store_chunks(document_id, chunks, embeddings)
            except Exception as e:
                logger.warning("[VectorStore] Dual-write to ChromaDB failed for %s: %s", document_id, e)
        return count

    count = chroma_store.store_chunks(document_id, chunks, embeddings)
    if settings.VECTOR_STORE_DUAL_WRITE:
        try:
            pgvector_store.upsert_chunks(document_id, user_id, chunks, embeddings)
        except Exception as e:
            logger.warning("[VectorStore] Dual-write to pgvector failed for %s: %s", document_id, e)
    return count


def document_has_vectors(document_id: str, user_id: str | None = None, collection_id: str | None = None) -> bool:
    if active_backend() == "pgvector":
        return pgvector_store.has_vectors(document_id, user_id=user_id)
    return chroma_store.collection_exists(collection_id or document_id)


def delete_document_vectors(document_id: str, user_id: str | None = None, collection_id: str | None = None) -> bool:
    ok_chroma = True
    ok_pg = True
    if active_backend() == "pgvector" or settings.VECTOR_STORE_DUAL_WRITE:
        ok_pg = pgvector_store.delete_document_vectors(document_id, user_id=user_id)
    if active_backend() == "chroma" or settings.VECTOR_STORE_DUAL_WRITE:
        ok_chroma = chroma_store.delete_collection(collection_id or document_id)
    return ok_pg if active_backend() == "pgvector" else ok_chroma
