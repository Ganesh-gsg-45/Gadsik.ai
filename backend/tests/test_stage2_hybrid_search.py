"""
Stage 2 Tests: Hybrid Search (Okapi BM25 + Dense Retrieval + RRF).

Run locally:
    pytest backend/tests/test_stage2_hybrid_search.py -v
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from app.rag.hybrid_search import (
    BM25Index,
    get_cached_bm25_index,
    get_or_build_bm25_index,
    invalidate_bm25_cache,
    reciprocal_rank_fusion,
    tokenize_technical,
)


def test_tokenize_technical_preserves_btech_terms():
    tokens = tokenize_technical("Explain BCNF, 3NF, and K-map simplification in DBMS.")
    assert "bcnf" in tokens
    assert "3nf" in tokens
    assert "k-map" in tokens
    assert "map" in tokens
    assert "explain" not in tokens
    assert "the" not in tokens


def test_bm25_ranks_exact_acronym_match_first():
    chunks = [
        {"chunk_id": "c1", "text": "Relational databases organize tables into rows and columns.", "page_number": 1},
        {"chunk_id": "c2", "text": "BCNF (Boyce-Codd Normal Form) eliminates redundancy from functional dependencies.", "page_number": 2},
        {"chunk_id": "c3", "text": "SQL joins combine data from multiple tables.", "page_number": 3},
    ]
    idx = BM25Index(chunks)
    hits = idx.search("What is BCNF?", top_k=3)
    assert len(hits) == 1
    assert hits[0]["chunk_id"] == "c2"
    assert hits[0]["bm25_score"] > 0


def test_rrf_boosts_chunk_present_in_both_lists():
    dense = [
        {"chunk_id": "d_only", "text": "Dense #1", "page_number": 1, "distance": 0.1, "score": 0.9},
        {"chunk_id": "both", "text": "Both #2/#1", "page_number": 2, "distance": 0.2, "score": 0.8},
    ]
    bm25 = [
        {"chunk_id": "both", "text": "Both #2/#1", "page_number": 2, "bm25_score": 4.2},
        {"chunk_id": "b_only", "text": "BM25 exact acronym", "page_number": 3, "bm25_score": 2.1},
    ]

    fused = reciprocal_rank_fusion(dense, bm25, rrf_k=60, top_k=3)
    assert [c["chunk_id"] for c in fused] == ["both", "d_only", "b_only"]
    assert fused[0]["retrieval_method"] == "hybrid"
    assert fused[1]["retrieval_method"] == "dense"
    assert fused[2]["retrieval_method"] == "bm25"
    # BM25-only hit still receives a non-zero normalized score for UI display
    assert 0.0 < fused[2]["score"] <= 1.0


def test_bm25_cache_invalidation():
    coll = "test_bm25_cache_coll"
    invalidate_bm25_cache(coll)
    chunks = [{"chunk_id": "c1", "text": "Dijkstra shortest path algorithm", "page_number": 1}]
    idx1 = get_or_build_bm25_index(coll, chunks, chunk_count=1)
    assert get_cached_bm25_index(coll, chunk_count=1) is idx1
    # Count change invalidates cache miss
    assert get_cached_bm25_index(coll, chunk_count=2) is None
    invalidate_bm25_cache(coll)
    assert get_cached_bm25_index(coll, chunk_count=1) is None


def test_query_collection_hybrid_rescues_bm25_only_hit():
    from app.rag import chroma_store

    fake_coll = MagicMock()
    fake_coll.count.return_value = 2
    fake_client = MagicMock()
    fake_client.get_collection.return_value = fake_coll

    dense_hits = [
        {"chunk_id": "c1", "text": "General overview of graphs", "page_number": 1, "chunk_index": 0, "distance": 0.2, "score": 0.8},
    ]
    all_chunks = [
        {"chunk_id": "c1", "text": "General overview of graphs", "page_number": 1, "chunk_index": 0},
        {"chunk_id": "c2", "text": "Bellman-Ford handles negative edge weights", "page_number": 5, "chunk_index": 1},
    ]

    invalidate_bm25_cache("hybrid_test_col")
    with (
        patch.object(chroma_store, "query_collection", return_value=dense_hits),
        patch.object(chroma_store, "get_chroma_client", return_value=fake_client),
        patch.object(chroma_store, "get_all_chunks", return_value=all_chunks),
    ):
        results = chroma_store.query_collection_hybrid(
            "hybrid_test_col",
            query_embedding=[0.1, 0.2],
            query_text="Bellman-Ford negative edge weights",
            top_k=2,
        )

    ids = {r["chunk_id"] for r in results}
    assert "c1" in ids and "c2" in ids
    bm25_hit = next(r for r in results if r["chunk_id"] == "c2")
    assert bm25_hit["retrieval_method"] == "bm25"


def test_query_collection_hybrid_falls_back_to_dense_when_query_empty():
    from app.rag import chroma_store

    dense_hits = [
        {"chunk_id": "c1", "text": "Overview", "page_number": 1, "chunk_index": 0, "distance": 0.2, "score": 0.8},
    ]
    with patch.object(chroma_store, "query_collection", return_value=dense_hits):
        results = chroma_store.query_collection_hybrid(
            "empty_query_col",
            query_embedding=[0.1, 0.2],
            query_text="   ",
            top_k=5,
        )
    assert results == dense_hits
