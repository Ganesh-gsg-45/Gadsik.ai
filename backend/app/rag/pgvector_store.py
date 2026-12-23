"""
Supabase pgvector backend implementing the shared vector-store interface.

Requires migration `backend/migrations/001_pgvector_hybrid.sql` to be applied
in Supabase before enabling `VECTOR_STORE_BACKEND=pgvector`.
"""

from __future__ import annotations

import logging
from typing import Any

from ..db.connection import get_pool

logger = logging.getLogger(__name__)

_UPSERT_BATCH_SIZE = 100


def _infer_element_type(text: str) -> str:
    if text.startswith("[Structured Table"):
        return "table"
    if text.startswith("[Visual / Chart Summary"):
        return "image_summary"
    if text.startswith("[OCR Page"):
        return "ocr"
    return "text"


def upsert_chunks(
    document_id: str,
    user_id: str,
    chunks: list[dict[str, Any]],
    embeddings: list[list[float]],
) -> int:
    """
    Batch-upserts chunk rows + 384-dim embeddings into `public.document_chunks`.
    Idempotent on `(document_id, chunk_index)`.
    """
    if len(chunks) != len(embeddings):
        raise ValueError("chunks and embeddings length mismatch")

    client = get_pool()
    rows: list[dict[str, Any]] = []
    for i, (chunk, emb) in enumerate(zip(chunks, embeddings)):
        text = chunk["text"]
        rows.append({
            "document_id": str(document_id),
            "user_id": str(user_id),
            "page_number": int(chunk["page_number"]),
            "chunk_index": int(chunk.get("chunk_index", i)),
            "element_type": chunk.get("element_type") or _infer_element_type(text),
            "content": text,
            "embedding": emb,
            "metadata": {
                "chunk_id": str(chunk.get("chunk_id", f"{document_id}_{i}")),
                "has_images": bool(chunk.get("has_images", False)),
                "has_tables": bool(chunk.get("has_tables", False)),
            },
        })

    for start in range(0, len(rows), _UPSERT_BATCH_SIZE):
        batch = rows[start : start + _UPSERT_BATCH_SIZE]
        client.table("document_chunks").upsert(
            batch, on_conflict="document_id,chunk_index"
        ).execute()

    return len(rows)


def has_vectors(document_id: str, user_id: str | None = None) -> bool:
    """Returns True if at least one chunk vector exists for `document_id`."""
    try:
        client = get_pool()
        q = (
            client.table("document_chunks")
            .select("id", count="exact")
            .eq("document_id", str(document_id))
            .limit(1)
        )
        if user_id:
            q = q.eq("user_id", str(user_id))
        res = q.execute()
        return (res.count or 0) > 0 or bool(res.data)
    except Exception as e:
        logger.warning("[pgvector] has_vectors failed for %s: %s", document_id, e)
        return False


def delete_document_vectors(document_id: str, user_id: str | None = None) -> bool:
    """Deletes all chunk vectors belonging to `document_id`."""
    try:
        client = get_pool()
        q = client.table("document_chunks").delete().eq("document_id", str(document_id))
        if user_id:
            q = q.eq("user_id", str(user_id))
        q.execute()
        return True
    except Exception as e:
        logger.warning("[pgvector] delete_document_vectors failed for %s: %s", document_id, e)
        return False


def query_hybrid(
    user_id: str,
    document_ids: list[str],
    query_embedding: list[float],
    query_text: str,
    top_k: int = 8,
    rrf_k: int = 60,
) -> list[dict[str, Any]]:
    """
    Runs server-side hybrid retrieval (`match_document_chunks_hybrid` RPC):
    pgvector cosine similarity + Postgres tsvector lexical search + RRF.
    """
    if not document_ids:
        return []

    client = get_pool()
    res = client.rpc(
        "match_document_chunks_hybrid",
        {
            "p_user_id": str(user_id),
            "p_document_ids": [str(d) for d in document_ids],
            "p_query_embedding": query_embedding,
            "p_query_text": query_text or "",
            "p_match_count": top_k,
            "p_rrf_k": rrf_k,
        },
    ).execute()

    rows = res.data or []
    results: list[dict[str, Any]] = []
    max_rrf = 2.0 / (rrf_k + 1)

    for row in rows:
        dense_score = float(row.get("dense_score") or 0.0)
        rrf_score = float(row.get("rrf_score") or 0.0)
        method = row.get("retrieval_method") or "hybrid"
        display_score = (
            round(max(0.0, min(1.0, dense_score)), 4)
            if method != "bm25"
            else round(min(1.0, rrf_score / max_rrf), 4)
        )
        results.append({
            "chunk_id": str(row["chunk_id"]),
            "document_id": str(row["document_id"]),
            "page_number": int(row["page_number"]),
            "chunk_index": int(row["chunk_index"]),
            "element_type": row.get("element_type") or "text",
            "text": row["content"],
            "distance": round(max(0.0, 1.0 - dense_score), 4),
            "score": display_score,
            "rrf_score": round(rrf_score, 6),
            "retrieval_method": method,
            "metadata": row.get("metadata") or {},
        })

    return results
