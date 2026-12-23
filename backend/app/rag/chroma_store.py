import logging
import chromadb
from ..config import settings
from .hybrid_search import (
    get_cached_bm25_index,
    get_or_build_bm25_index,
    invalidate_bm25_cache,
    reciprocal_rank_fusion,
)

logger = logging.getLogger(__name__)

_client = None


def get_chroma_client() -> chromadb.PersistentClient:
    global _client
    if _client is None:
        _client = chromadb.PersistentClient(path=settings.CHROMA_PATH)
    return _client


def get_or_create_collection(collection_name: str):
    """
    Gets or creates a ChromaDB collection.
    All NEW collections are always created with cosine distance so that
    distances returned are in [0, 2] and can be compared against a consistent
    threshold (0 = identical, 1 = orthogonal, 2 = opposite direction).
    """
    client = get_chroma_client()
    return client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"},
    )


def store_chunks(
    collection_name: str,
    chunks: list[dict],
    embeddings: list[list[float]],
) -> int:
    """
    Upserts chunk embeddings into a ChromaDB cosine-distance collection.
    Returns the total number of vectors now stored in the collection.
    """
    collection = get_or_create_collection(collection_name)

    ids = [str(chunk["chunk_id"]) for chunk in chunks]
    texts = [chunk["text"] for chunk in chunks]
    metadatas = [
        {
            "page_number": chunk["page_number"],
            "chunk_index": chunk.get("chunk_index", i),
            "document_id": collection_name,
        }
        for i, chunk in enumerate(chunks)
    ]

    _UPSERT_BATCH = 500
    for start in range(0, len(ids), _UPSERT_BATCH):
        end = start + _UPSERT_BATCH
        collection.upsert(
            ids=ids[start:end],
            embeddings=embeddings[start:end],
            documents=texts[start:end],
            metadatas=metadatas[start:end],
        )

    invalidate_bm25_cache(collection_name)
    return collection.count()


def collection_exists(collection_name: str) -> bool:
    """Returns True if a ChromaDB collection exists and has at least one vector."""
    client = get_chroma_client()
    try:
        collection = client.get_collection(collection_name)
        return collection.count() > 0
    except Exception:
        return False


def delete_collection(collection_name: str) -> bool:
    """Deletes a ChromaDB collection. Returns True on success."""
    client = get_chroma_client()
    invalidate_bm25_cache(collection_name)
    try:
        client.delete_collection(name=collection_name)
        return True
    except Exception:
        return False


def query_collection(
    collection_name: str,
    query_embedding: list[float],
    query_text: str = "",
    top_k: int = 6,
    n_candidates: int = 15,
    max_distance: float = 0.85,
) -> list[dict]:
    """
    Semantic vector retrieval with two critical bug fixes:

    FIX 1 — Distance-metric normalisation
    ──────────────────────────────────────
    ChromaDB can store a collection under two different distance spaces:

      • "cosine"  – distance is in [0, 2]:  0 = identical vectors
      • "l2"      – distance is squared Euclidean (ℓ²). For *unit-normalised*
                    embeddings (which all-MiniLM-L6-v2 produces when
                    normalize_embeddings=True) the two metrics are related by:
                       d_cosine = d_l2² / 2
                    So raw L2 distances of 1.1–1.6 correspond to cosine
                    distances of 0.55–0.80 — well within a useful range.

    Legacy collections (created before the metadata fix) have no "hnsw:space"
    metadata and therefore default to L2.  The old code used their raw L2 values
    directly against a cosine threshold (0.70), causing every candidate to be
    immediately discarded.

    FIX 2 — Relaxed semantic threshold + keyword-overlap rescue
    ───────────────────────────────────────────────────────────
    all-MiniLM-L6-v2 is a compact bi-encoder.  For short, specific queries
    (names, dates, codes, numerical values), cosine similarity of relevant
    chunks can be as low as 0.15–0.30 (cosine distance 0.70–0.85).  The old
    hard threshold of 0.70 rejected these correct matches.

    New strategy:
      1. Normalise every raw distance to its cosine equivalent.
      2. Accept a chunk if its cosine distance ≤ max_distance (0.85 default).
      3. Additionally accept a chunk — regardless of distance — if it shares at
         least one meaningful token (≥3 chars) with the query.  This rescues
         exact names, ID numbers, dates, and technical terms that the dense
         model may not embed close to the query phrasing.
      4. Still reject anything whose distance > 0.92 AND has no keyword overlap,
         so truly irrelevant content is never shown.
    """
    # Resolve the actual collection object (do NOT call get_or_create_collection
    # here because that would force new metadata onto a legacy L2 collection
    # and corrupt its indexing).
    client = get_chroma_client()
    try:
        collection = client.get_collection(collection_name)
    except Exception:
        # Collection does not exist yet — nothing to retrieve.
        logger.warning("[RAG] Collection not found: %s", collection_name)
        return []

    count = collection.count()
    if count == 0:
        logger.warning("[RAG] Collection %s exists but has 0 chunks", collection_name)
        return []

    actual_candidates = min(n_candidates, count)

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=actual_candidates,
        include=["documents", "metadatas", "distances"],
    )

    # ── Detect stored distance metric ────────────────────────────────────────
    # collection.metadata is None for legacy collections (created without
    # hnsw:space) → they use L2 by default.
    meta = collection.metadata or {}
    space = meta.get("hnsw:space", "l2")

    # ── Build query token set for keyword rescue ──────────────────────────────
    # Only tokens of ≥ 3 chars are meaningful; punctuation is stripped.
    import re
    query_words: set[str] = set()
    if query_text:
        query_words = {
            w.lower()
            for w in re.findall(r"[a-zA-Z0-9']+", query_text)
            if len(w) >= 3
        }

    retrieved: list[dict] = []

    for i in range(len(results["ids"][0])):
        raw_dist = results["distances"][0][i]

        # Normalise to cosine distance in [0, 2]
        if space == "l2":
            # For unit-normalised vectors: d_cosine = d_l2_squared / 2
            cos_dist = raw_dist / 2.0
        else:
            cos_dist = raw_dist

        cos_sim = round(max(0.0, min(1.0, 1.0 - cos_dist)), 4)

        # Keyword overlap rescue: does the chunk contain any query tokens?
        doc_text = results["documents"][0][i]
        doc_words = {
            w.lower()
            for w in re.findall(r"[a-zA-Z0-9']+", doc_text)
            if len(w) >= 3
        }
        overlap = len(query_words & doc_words) if query_words else 0

        # Accept logic:
        #   – within distance threshold, OR
        #   – has meaningful keyword overlap (but cap at 0.92 to avoid noise)
        passes_distance = cos_dist <= max_distance
        passes_keyword  = overlap > 0 and cos_dist <= 0.92

        if not passes_distance and not passes_keyword:
            # Results are sorted by ascending distance, so once distance exceeds
            # 0.92 AND there is no keyword match, all remaining results are worse.
            if cos_dist > 0.92:
                break
            continue

        retrieved.append({
            "chunk_id":    results["ids"][0][i],
            "text":        doc_text,
            "page_number": results["metadatas"][0][i]["page_number"],
            "chunk_index": results["metadatas"][0][i].get("chunk_index", i),
            "distance":    round(cos_dist, 4),
            "score":       cos_sim,
        })

        if len(retrieved) >= top_k:
            break

    logger.debug(
        "[RAG] collection=%s space=%s candidates=%d returned=%d query=%r",
        collection_name, space, actual_candidates, len(retrieved), query_text[:60],
    )
    return retrieved


def get_all_chunks(collection_name: str) -> list[dict]:
    """
    Retrieves all chunks from a collection (used for full-text analysis,
    summarisation, and BM25 index building). Returns an empty list if the
    collection does not exist.
    """
    client = get_chroma_client()
    try:
        collection = client.get_collection(collection_name)
    except Exception:
        return []

    data = collection.get()
    chunks = []
    if data and data.get("documents"):
        for i, doc_text in enumerate(data["documents"]):
            meta = data["metadatas"][i] if data.get("metadatas") else {}
            chunks.append({
                "chunk_id": data["ids"][i],
                "text": doc_text,
                "page_number": meta.get("page_number", 1),
                "chunk_index": meta.get("chunk_index", i),
            })
    return chunks


def query_collection_hybrid(
    collection_name: str,
    query_embedding: list[float],
    query_text: str = "",
    top_k: int = 6,
    n_candidates: int = 20,
    max_distance: float = 0.85,
    rrf_k: int = 60,
    dense_weight: float = 1.0,
    bm25_weight: float = 1.0,
) -> list[dict]:
    """
    Hybrid Retrieval: Dense ChromaDB cosine similarity + Okapi BM25 lexical
    search fused with Reciprocal Rank Fusion (RRF).

    Falls back gracefully to dense-only results when `query_text` is empty.
    """
    dense_results = query_collection(
        collection_name=collection_name,
        query_embedding=query_embedding,
        query_text=query_text,
        top_k=n_candidates,
        n_candidates=n_candidates,
        max_distance=max_distance,
    )

    if not query_text or not query_text.strip():
        return dense_results[:top_k]

    client = get_chroma_client()
    try:
        collection = client.get_collection(collection_name)
        chunk_count = collection.count()
    except Exception:
        return dense_results[:top_k]

    if chunk_count == 0:
        return []

    bm25_index = get_cached_bm25_index(collection_name, chunk_count)
    if bm25_index is None:
        all_chunks = get_all_chunks(collection_name)
        bm25_index = get_or_build_bm25_index(collection_name, all_chunks, chunk_count)

    bm25_results = bm25_index.search(query_text, top_k=n_candidates)

    fused = reciprocal_rank_fusion(
        dense_results=dense_results,
        bm25_results=bm25_results,
        rrf_k=rrf_k,
        dense_weight=dense_weight,
        bm25_weight=bm25_weight,
        top_k=top_k,
    )

    logger.debug(
        "[Hybrid RAG] collection=%s dense=%d bm25=%d fused=%d query=%r",
        collection_name, len(dense_results), len(bm25_results), len(fused), query_text[:60],
    )
    return fused
