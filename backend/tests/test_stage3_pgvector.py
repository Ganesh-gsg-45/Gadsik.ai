"""
Stage 3 Tests: Supabase pgvector Adapter, Batched Upserts, Hybrid RPC & OCR Metadata.

Run locally:
    pytest backend/tests/test_stage3_pgvector.py -v
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from app.rag import multimodal, pgvector_store, vector_store
from app.rag.chunking import chunk_text


def test_pgvector_upsert_batches_large_documents():
    fake_table = MagicMock()
    fake_table.upsert.return_value.execute.return_value = MagicMock(data=[])
    fake_client = MagicMock()
    fake_client.table.return_value = fake_table

    chunks = [
        {"chunk_id": f"d1_{i}", "chunk_index": i, "page_number": 1, "text": f"[OCR Page 1]: line {i}"}
        for i in range(250)
    ]
    embeddings = [[0.1, 0.2, 0.3] for _ in range(250)]

    with patch.object(pgvector_store, "get_pool", return_value=fake_client):
        stored = pgvector_store.upsert_chunks("doc-1", "user-1", chunks, embeddings)

    assert stored == 250
    # 250 chunks at batch size 100 -> 3 upsert calls
    assert fake_table.upsert.call_count == 3
    first_batch = fake_table.upsert.call_args_list[0].args[0]
    assert first_batch[0]["element_type"] == "ocr"


def test_pgvector_query_hybrid_normalizes_rpc_rows():
    fake_client = MagicMock()
    fake_client.rpc.return_value.execute.return_value = MagicMock(
        data=[
            {
                "chunk_id": "c-1",
                "document_id": "d-1",
                "page_number": 4,
                "chunk_index": 2,
                "element_type": "table",
                "content": "| A | B |",
                "metadata": {"has_tables": True},
                "dense_score": 0.85,
                "lexical_rank": 0.4,
                "rrf_score": 0.032,
                "retrieval_method": "hybrid",
            },
            {
                "chunk_id": "c-2",
                "document_id": "d-1",
                "page_number": 7,
                "chunk_index": 5,
                "element_type": "text",
                "content": "BCNF definition",
                "metadata": {},
                "dense_score": 0.0,
                "lexical_rank": 0.9,
                "rrf_score": 0.016,
                "retrieval_method": "bm25",
            },
        ]
    )

    with patch.object(pgvector_store, "get_pool", return_value=fake_client):
        results = pgvector_store.query_hybrid(
            user_id="user-1",
            document_ids=["d-1"],
            query_embedding=[0.1, 0.2],
            query_text="BCNF table",
            top_k=5,
        )

    assert len(results) == 2
    assert results[0]["retrieval_method"] == "hybrid"
    assert results[0]["element_type"] == "table"
    assert results[0]["score"] == 0.85
    assert results[1]["retrieval_method"] == "bm25"
    assert 0.0 < results[1]["score"] <= 1.0


def test_vector_store_adapter_routes_and_dual_writes():
    chunks = [{"chunk_id": "d1_0", "chunk_index": 0, "page_number": 1, "text": "hello"}]
    embeddings = [[1.0, 0.0]]

    with (
        patch.object(vector_store.settings, "VECTOR_STORE_BACKEND", "chroma"),
        patch.object(vector_store.settings, "VECTOR_STORE_DUAL_WRITE", True),
        patch.object(vector_store.chroma_store, "store_chunks", return_value=1) as mock_chroma,
        patch.object(vector_store.pgvector_store, "upsert_chunks", return_value=1) as mock_pg,
    ):
        count = vector_store.store_document_chunks("d1", "u1", chunks, embeddings)

    assert count == 1
    mock_chroma.assert_called_once()
    mock_pg.assert_called_once()


def test_chunk_text_propagates_multimodal_page_flags():
    pages = [
        {"page_number": 2, "text": "Diagram description.", "has_images": True, "has_tables": False, "is_ocr": True}
    ]
    chunks = chunk_text(pages, document_id="doc-mm")
    assert len(chunks) == 1
    assert chunks[0]["has_images"] is True
    assert chunks[0]["has_tables"] is False
    assert chunks[0]["is_ocr"] is True


def test_gemini_vision_client_is_singleton():
    multimodal._gemini_client = None
    fake_client = MagicMock()
    with (
        patch.object(multimodal.settings, "GEMINI_API_KEY", "test-key"),
        patch.object(multimodal.genai, "Client", return_value=fake_client) as mock_ctor,
    ):
        c1 = multimodal._get_gemini_client()
        c2 = multimodal._get_gemini_client()

    assert c1 is c2
    mock_ctor.assert_called_once()
    multimodal._gemini_client = None
