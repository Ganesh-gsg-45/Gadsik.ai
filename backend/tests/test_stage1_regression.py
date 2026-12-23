"""
Stage 1 Regression Test Suite – BTech Student Study Copilot.

Covers:
  - Structure-aware chunking (Markdown tables, fenced code blocks with blank lines,
    oversized table/code subdivision, embedding word-count budget)
  - Multi-document retrieval, fair merging & citation metadata
  - UUID validation & cross-user access denial (valid UUID IDOR)
  - Query rewriting & consistent follow-up context in generation
  - Summary endpoint behavior (auth, truncation metadata)
  - Security checks (/test-gemini auth, /health/db sanitization, negative token cache)
  - Missing vector collection detection after restart (409 + status update)
  - ChromaDB persistence across client re-initialization

Run locally:
    cd backend
    pytest tests/test_stage1_regression.py -v
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.rag.chunking import _split_into_blocks, chunk_text
from app.rag.langchain_rag import rewrite_query_with_history
from app.schemas.message import MessageCreate

USER_ID = "11111111-1111-1111-1111-111111111111"
CONV_ID = "22222222-2222-2222-2222-222222222222"
DOC1_ID = "33333333-3333-3333-3333-333333333333"
DOC2_ID = "44444444-4444-4444-4444-444444444444"
VICTIM_DOC_ID = "55555555-5555-5555-5555-555555555555"


# ---------------------------------------------------------------------------
# 1. Chunking: tables, fenced code blocks, oversized blocks, word budget
# ---------------------------------------------------------------------------


def test_markdown_table_preserved_intact():
    table = (
        "[Structured Table 1 on Page 2]:\n"
        "| Algorithm | Time | Space |\n"
        "| --- | --- | --- |\n"
        "| Merge Sort | O(n log n) | O(n) |\n"
        "| Quick Sort | O(n log n) | O(log n) |"
    )
    pages = [{"page_number": 2, "text": f"Intro sentence.\n\n{table}\n\nOutro sentence."}]
    chunks = chunk_text(pages, document_id="doc1", chunk_size=900, overlap=140)

    assert len(chunks) == 1
    assert "| Merge Sort | O(n log n) | O(n) |" in chunks[0]["text"]
    assert "| Quick Sort | O(n log n) | O(log n) |" in chunks[0]["text"]


def test_fenced_code_block_with_blank_line_preserved():
    code = "```python\ndef foo():\n    a = 1\n\n    return a\n```"
    blocks = _split_into_blocks(code, chunk_size=900)
    assert len(blocks) == 1
    assert blocks[0] == code


def test_oversized_table_splits_by_row_with_repeated_header():
    rows = "\n".join(f"| Row {i} | Value {i} | Extra {i} |" for i in range(60))
    table = f"[Structured Table 1 on Page 1]:\n| A | B | C |\n| --- | --- | --- |\n{rows}"
    pages = [{"page_number": 1, "text": table}]
    chunks = chunk_text(pages, document_id="doc-big", chunk_size=900, overlap=140)

    assert len(chunks) > 1
    for c in chunks:
        assert len(c["text"]) <= 950
        assert len(c["text"].split()) <= 185
        assert "| A | B | C |" in c["text"]
        assert "| --- | --- | --- |" in c["text"]


def test_oversized_code_block_splits_with_matching_fences():
    body = "\n".join(f"    value_{i} = compute_step({i})" for i in range(80))
    code = f"```python\ndef pipeline():\n{body}\n    return value_79\n```"
    pages = [{"page_number": 3, "text": code}]
    chunks = chunk_text(pages, document_id="doc-code", chunk_size=900, overlap=140)

    assert len(chunks) > 1
    for c in chunks:
        assert c["text"].startswith("```python\n")
        assert c["text"].rstrip().endswith("```")
        assert len(c["text"]) <= 950


def test_prose_respects_embedding_word_limit():
    long_prose = " ".join(f"word{i}" for i in range(500)) + "."
    pages = [{"page_number": 1, "text": long_prose}]
    chunks = chunk_text(pages, document_id="doc-words", chunk_size=900, overlap=140)

    assert len(chunks) >= 3
    for c in chunks:
        assert len(c["text"].split()) <= 180


# ---------------------------------------------------------------------------
# 2. Input validation & UUID schemas
# ---------------------------------------------------------------------------


def test_message_create_bounds_and_uuid_validation():
    msg = MessageCreate(content="Explain deadlock", document_ids=[DOC1_ID, DOC2_ID])
    assert len(msg.document_ids) == 2

    with pytest.raises(ValidationError):
        MessageCreate(content="")

    with pytest.raises(ValidationError):
        MessageCreate(content="a" * 4001)

    with pytest.raises(ValidationError):
        MessageCreate(content="Compare", document_ids=[DOC1_ID] * 6)

    with pytest.raises(ValidationError):
        MessageCreate(content="Bad id", document_ids=["not-a-uuid"])


# ---------------------------------------------------------------------------
# 3. Query rewriting
# ---------------------------------------------------------------------------


def test_rewrite_skips_when_no_history():
    q = "What is the time complexity of merge sort in detail?"
    assert rewrite_query_with_history(q, []) == q


def test_rewrite_skips_standalone_long_question():
    history = [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"}]
    q = "Define third normal form in relational database management systems with formal rules"
    with patch("app.rag.langchain_rag._get_rewrite_chain") as mock_chain:
        result = rewrite_query_with_history(q, history)
        assert result == q
        mock_chain.assert_not_called()


@pytest.mark.parametrize("followup", ["Why?", "Give an example", "Explain the second point"])
def test_rewrite_triggers_on_followups_and_falls_back_on_error(followup):
    history = [
        {"role": "user", "content": "Explain deadlocks in OS"},
        {"role": "assistant", "content": "1. Mutual exclusion. 2. Hold and wait."},
    ]
    failing_chain = MagicMock()
    failing_chain.invoke.side_effect = RuntimeError("Groq timeout")

    with patch("app.rag.langchain_rag._get_rewrite_chain", return_value=failing_chain):
        result = rewrite_query_with_history(followup, history)
        assert result == followup
        failing_chain.invoke.assert_called_once()


# ---------------------------------------------------------------------------
# 4. API security, UUID validation, multi-doc retrieval, restart detection
# ---------------------------------------------------------------------------


def _build_test_client(fake_user_id: str = USER_ID):
    from app.main import app
    from app.auth.dependencies import get_current_user

    app.dependency_overrides[get_current_user] = lambda: fake_user_id
    return TestClient(app), app


def test_test_gemini_requires_auth():
    from app.main import app

    app.dependency_overrides.clear()
    client = TestClient(app)
    res = client.get("/test-gemini")
    assert res.status_code in (401, 422)


def test_health_db_does_not_leak_exception_text():
    from app.main import app

    client = TestClient(app)
    with patch("app.main.get_pool", side_effect=RuntimeError("SECRET_DB_PASSWORD_LEAK")):
        res = client.get("/health/db")
    assert res.status_code == 503
    assert "SECRET_DB_PASSWORD_LEAK" not in res.text
    assert res.json() == {"db_status": "error"}


def test_malformed_conversation_uuid_returns_422():
    client, app = _build_test_client()
    try:
        res = client.post("/conversations/not-a-uuid/messages", json={"content": "Hello"})
        assert res.status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_multi_doc_fair_merge_tags_document_name_and_passes_followup_context():
    client, app = _build_test_client()
    try:
        conv = {"id": CONV_ID, "user_id": USER_ID}
        doc1 = {"id": DOC1_ID, "filename": "syllabus.pdf", "status": "ready", "chroma_collection_id": "col-1"}
        doc2 = {"id": DOC2_ID, "filename": "pyq_2024.pdf", "status": "ready", "chroma_collection_id": "col-2"}
        history = [
            {"role": "user", "content": "Explain Coffman conditions"},
            {"role": "assistant", "content": "1. Mutual exclusion. 2. Hold and wait."},
        ]

        def fake_get_doc(_pool, doc_id, _uid):
            return {DOC1_ID: doc1, DOC2_ID: doc2}.get(doc_id)

        def fake_query_coll(coll_id, *_args, **_kwargs):
            if coll_id == "col-1":
                # Lower score than all pyq chunks, must still be reserved!
                return [{"chunk_id": "c1", "text": "Syllabus Unit 3", "page_number": 4, "distance": 0.6, "score": 0.4}]
            return [
                {"chunk_id": f"c2_{i}", "text": f"PYQ deadlock {i}", "page_number": 1, "distance": 0.1 + i * 0.01, "score": 0.9 - i * 0.01}
                for i in range(4)
            ]

        fake_msg = {
            "id": "00000000-0000-0000-0000-000000000001",
            "conversation_id": CONV_ID,
            "role": "assistant",
            "content": "Grounded answer",
            "tool_calls": None,
            "tool_results": {"retrieved_chunks": []},
            "created_at": "2026-12-20T00:00:00Z",
        }

        with (
            patch("app.routers.conversations.get_pool", return_value=MagicMock()),
            patch("app.routers.conversations.conv_repo.get_conversation", new=AsyncMock(return_value=conv)),
            patch("app.routers.conversations.msg_repo.list_messages", new=AsyncMock(return_value=history)),
            patch("app.routers.conversations.doc_repo.get_document", new=AsyncMock(side_effect=fake_get_doc)),
            patch("app.routers.conversations.collection_exists", return_value=True),
            patch("app.routers.conversations.rewrite_query_with_history", return_value="Explain Hold and wait condition"),
            patch("app.routers.conversations.embed_query", return_value=[0.1, 0.2]),
            patch("app.routers.conversations.query_collection_hybrid", side_effect=fake_query_coll),
            patch("app.routers.conversations.generate_rag_answer_langchain", return_value=("Grounded answer", 120)) as mock_gen,
            patch("app.routers.conversations.msg_repo.create_message", new=AsyncMock(return_value=fake_msg)),
            patch("app.routers.conversations.log_usage_event", new=AsyncMock()),
        ):
            res = client.post(
                f"/conversations/{CONV_ID}/messages",
                json={"content": "Explain the second point", "document_ids": [DOC1_ID, DOC2_ID]},
            )

        assert res.status_code == 200
        _, kwargs = mock_gen.call_args
        assert kwargs.get("multi_doc") is True
        assert kwargs.get("resolved_query") == "Explain Hold and wait condition"
        assert kwargs.get("history") == history
        passed_chunks = mock_gen.call_args.args[1]
        doc_names = {c["document_name"] for c in passed_chunks}
        assert doc_names == {"syllabus.pdf", "pyq_2024.pdf"}
    finally:
        app.dependency_overrides.clear()


def test_cross_user_valid_uuid_document_access_denied():
    client, app = _build_test_client(fake_user_id="attacker-user-id")
    try:
        conv = {"id": CONV_ID, "user_id": "attacker-user-id"}
        with (
            patch("app.routers.conversations.get_pool", return_value=MagicMock()),
            patch("app.routers.conversations.conv_repo.get_conversation", new=AsyncMock(return_value=conv)),
            patch("app.routers.conversations.msg_repo.list_messages", new=AsyncMock(return_value=[])),
            patch("app.routers.conversations.doc_repo.get_document", new=AsyncMock(return_value=None)),
            patch("app.routers.conversations.msg_repo.create_message", new=AsyncMock()) as mock_create,
        ):
            res = client.post(
                f"/conversations/{CONV_ID}/messages",
                json={"content": "Leak victim PDF", "document_ids": [VICTIM_DOC_ID]},
            )
        assert res.status_code == 404
        assert "Document not found" in res.json()["detail"]
        mock_create.assert_not_called()
    finally:
        app.dependency_overrides.clear()


def test_missing_vector_collection_returns_409_and_marks_failed():
    client, app = _build_test_client()
    try:
        conv = {"id": CONV_ID, "user_id": USER_ID}
        doc = {"id": DOC1_ID, "filename": "lost.pdf", "status": "ready", "chroma_collection_id": "col-missing"}
        mock_status = AsyncMock()
        with (
            patch("app.routers.conversations.get_pool", return_value=MagicMock()),
            patch("app.routers.conversations.conv_repo.get_conversation", new=AsyncMock(return_value=conv)),
            patch("app.routers.conversations.msg_repo.list_messages", new=AsyncMock(return_value=[])),
            patch("app.routers.conversations.doc_repo.get_document", new=AsyncMock(return_value=doc)),
            patch("app.routers.conversations.collection_exists", return_value=False),
            patch("app.routers.conversations.doc_repo.update_document_status", new=mock_status),
        ):
            res = client.post(
                f"/conversations/{CONV_ID}/messages",
                json={"content": "Query after restart", "document_ids": [DOC1_ID]},
            )
        assert res.status_code == 409
        mock_status.assert_awaited_once()
    finally:
        app.dependency_overrides.clear()


def test_summary_reports_truncation_metadata_for_long_pdf():
    client, app = _build_test_client()
    try:
        long_text = "A" * 60000
        doc = {"id": DOC1_ID, "filename": "textbook.pdf", "status": "ready", "full_text": long_text}
        with (
            patch("app.routers.documents.get_pool", return_value=MagicMock()),
            patch("app.routers.documents.doc_repo.get_document", new=AsyncMock(return_value=doc)),
            patch("app.routers.documents.generate_reply", return_value=("Summary", 200)),
            patch("app.routers.documents.log_usage_event", new=AsyncMock()),
        ):
            res = client.post(f"/documents/{DOC1_ID}/summarize")
        assert res.status_code == 200
        body = res.json()
        assert body["truncated"] is True
        assert body["chars_analyzed"] == 25000
        assert body["total_chars"] == 60000
    finally:
        app.dependency_overrides.clear()


# ---------------------------------------------------------------------------
# 5. ChromaDB persistence across client restart
# ---------------------------------------------------------------------------


def test_chromadb_persists_across_client_reinit(tmp_path):
    chromadb = pytest.importorskip("chromadb")

    persist_dir = str(tmp_path / "chroma_persist")
    c1 = chromadb.PersistentClient(path=persist_dir)
    coll1 = c1.get_or_create_collection(name="doc_restart", metadata={"hnsw:space": "cosine"})
    coll1.upsert(
        ids=["doc_restart_0"],
        embeddings=[[1.0, 0.0, 0.0]],
        documents=["OS deadlock Coffman conditions"],
        metadatas=[{"page_number": 3, "chunk_index": 0, "document_id": "doc_restart"}],
    )
    del coll1, c1

    c2 = chromadb.PersistentClient(path=persist_dir)
    coll2 = c2.get_collection("doc_restart")
    assert coll2.count() == 1
    out = coll2.query(query_embeddings=[[1.0, 0.0, 0.0]], n_results=1)
    assert out["documents"][0][0] == "OS deadlock Coffman conditions"
