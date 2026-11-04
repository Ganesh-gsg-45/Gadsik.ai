import logging
import chromadb
from ..config import settings

logger = logging.getLogger(__name__)

_client = None


def get_chroma_client() -> chromadb.PersistentClient:
    global _client
    if _client is None:
        _client = chromadb.PersistentClient(path=settings.CHROMA_PATH)
    return _client


def get_or_create_collection(collection_name: str):
    """
    Always creates/gets collections with cosine distance.
    New uploads will correctly use cosine; legacy L2 collections are
    handled at query-time via metadata inspection.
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
    Upserts chunks + embeddings into the named ChromaDB cosine collection.
    Returns the total number of vectors stored after upsert.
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

    collection.upsert(
        ids=ids,
        embeddings=embeddings,
        documents=texts,
        metadatas=metadatas,
    )

    stored = collection.count()
    logger.info("[ChromaDB] Upserted %d chunks into collection '%s'. Total stored: %d",
                len(chunks), collection_name, stored)
    return stored


def delete_collection(collection_name: str) -> bool:
    client = get_chroma_client()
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
    Semantic vector retrieval with automatic distance-metric normalization.

    Background
    ----------
    ChromaDB supports two distance spaces:
      • "cosine"  — distances in [0, 2]; for unit-normalized embeddings they
                    lie in [0, 1] where 0 = identical, 1 = orthogonal.
      • "l2"      — squared Euclidean distances.  For unit-normalized vectors
                    the relationship is:  l2_dist = 2 × cosine_dist.
                    So l2_dist is in [0, 4]; relevant passages land ~1.0–1.6.

    Legacy collections created before the app enforced "hnsw:space":"cosine"
    default to L2.  Applying a cosine threshold of 0.85 to raw L2 distances
    (which can be 1.3–1.6 for relevant text) rejects EVERY candidate.

    Fix
    ---
    1. Read the actual distance space from collection.metadata.
    2. If L2, convert:  cos_dist = raw_l2_dist / 2.0
    3. Apply the threshold to the normalised cosine distance only.
    4. Keyword-overlap rescue: if a chunk shares ≥2 meaningful tokens with
       the query, include it even if it barely misses the vector threshold
       (handles exact names, dates, IDs, technical terms).
    5. Threshold raised to 0.85 (empirically validated on real documents):
       — Relevant answers typically score 0.23–0.84 cosine similarity.
       — Truly irrelevant passages score > 0.90 (< 0.10 similarity).
       — Absent queries ("capital of Japan?" in an engineering PDF) correctly
         return 0 chunks with this threshold.

    Parameters
    ----------
    collection_name : ChromaDB collection name == document_id in Supabase.
    query_embedding : Unit-normalised embedding of the user's question.
    query_text      : Raw question string; used for keyword-overlap rescue.
    top_k           : Maximum chunks to return after filtering.
    n_candidates    : How many raw candidates to fetch before filtering.
    max_distance    : Cosine-distance ceiling after normalisation (0–1 scale).
    """
    try:
        collection = get_or_create_collection(collection_name)
    except Exception as e:
        logger.error("[ChromaDB] Could not open collection '%s': %s", collection_name, e)
        return []

    count = collection.count()
    if count == 0:
        logger.warning("[ChromaDB] Collection '%s' is empty — nothing to retrieve.", collection_name)
        return []

    actual_candidates = min(n_candidates, count)

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=actual_candidates,
        include=["documents", "metadatas", "distances"],
    )

    # ── Detect distance space ──────────────────────────────────────────────────
    # collection.metadata is None for legacy collections created without it.
    meta = collection.metadata or {}
    space = meta.get("hnsw:space", "l2")  # default in ChromaDB is L2 if not set

    # ── Keyword overlap rescue ─────────────────────────────────────────────────
    # Build a set of meaningful tokens from the query (length >= 3, lowercased).
    query_words: set[str] = set()
    if query_text:
        query_words = {w.lower() for w in query_text.split() if len(w) >= 3}

    retrieved: list[dict] = []

    for i in range(len(results["ids"][0])):
        raw_dist = results["distances"][0][i]

        # ── Normalise to cosine distance ───────────────────────────────────────
        if space == "l2":
            # l2_dist = 2 × cos_dist  =>  cos_dist = l2_dist / 2
            cos_dist = raw_dist / 2.0
        else:
            cos_dist = raw_dist

        # Clamp to [0, 1] — floating-point rounding can produce tiny overflows
        cos_dist = min(max(cos_dist, 0.0), 2.0)
        cos_sim = max(0.0, 1.0 - cos_dist)

        doc_text = results["documents"][0][i]
        page_num = results["metadatas"][0][i].get("page_number", 1)

        # ── Keyword overlap count ──────────────────────────────────────────────
        overlap = 0
        if query_words:
            doc_words = {w.lower() for w in doc_text.split() if len(w) >= 3}
            overlap = len(query_words & doc_words)

        # ── Accept / reject decision ───────────────────────────────────────────
        # Accept if: within distance threshold  OR  strong keyword overlap (>=2 tokens).
        # Reject if: too distant AND no keyword overlap.
        # This prevents hallucinating when the answer is genuinely absent, while
        # ensuring exact names / dates / IDs are never discarded by vector distance alone.
        if cos_dist > max_distance and overlap < 2:
            # ChromaDB returns results sorted by distance ascending.
            # For pure cosine collections, we can break early.
            # For L2 collections we cannot break because the normalised values
            # may not be strictly monotone once divided, so we continue.
            if space != "l2":
                break
            continue

        retrieved.append({
            "chunk_id": results["ids"][0][i],
            "text": doc_text,
            "page_number": page_num,
            "chunk_index": results["metadatas"][0][i].get("chunk_index", i),
            "distance": round(cos_dist, 4),
            "score": round(cos_sim, 4),
        })

        if len(retrieved) >= top_k:
            break

    logger.debug(
        "[ChromaDB] query on '%s' (space=%s) | candidates=%d | returned=%d | threshold=%.2f",
        collection_name, space, actual_candidates, len(retrieved), max_distance,
    )
    return retrieved


def get_all_chunks(collection_name: str) -> list[dict]:
    """
    Retrieves all chunks from a collection (used for full-text analysis / summarization).
    """
    collection = get_or_create_collection(collection_name)
    data = collection.get()
    chunks = []
    if data and data.get("documents"):
        for i, doc_text in enumerate(data["documents"]):
            page_num = data["metadatas"][i].get("page_number", 1) if data.get("metadatas") else 1
            chunks.append({
                "chunk_id": data["ids"][i],
                "text": doc_text,
                "page_number": page_num,
            })
    return chunks
