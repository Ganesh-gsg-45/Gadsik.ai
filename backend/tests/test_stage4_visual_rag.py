"""
Stage 4 Tests: Conditional Visual Retrieval & Vision LLM Reasoning.

Run locally:
    pytest backend/tests/test_stage4_visual_rag.py -v
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from fastapi.testclient import TestClient

from app.rag import visual_rag

USER_ID = "11111111-1111-1111-1111-111111111111"
CONV_ID = "22222222-2222-2222-2222-222222222222"
DOC_ID = "33333333-3333-3333-3333-333333333333"


def test_is_visual_query_skips_plain_text_questions():
    chunks = [{"chunk_id": "c1", "text": "Deadlock occurs when four Coffman conditions hold.", "page_number": 3}]
    assert visual_rag.is_visual_query("What are the four Coffman conditions?", chunks) is False


def test_is_visual_query_triggers_on_visual_keywords():
    chunks = [{"chunk_id": "c1", "text": "CPU scheduling overview.", "page_number": 5}]
    assert visual_rag.is_visual_query("Explain the block diagram of CPU architecture", chunks) is True
    assert visual_rag.is_visual_query("Simplify the K-map on page 5", chunks) is True
    assert visual_rag.is_visual_query("Read the flowchart steps", chunks) is True


def test_is_visual_query_triggers_on_visual_chunk_metadata():
    chunks = [
        {"chunk_id": "c1", "text": "Some caption", "page_number": 2, "has_images": True},
        {"chunk_id": "c2", "text": "Plain paragraph", "page_number": 3},
    ]
    assert visual_rag.is_visual_query("What does this show?", chunks) is True


def test_select_visual_pages_prioritizes_visual_and_caps_at_3():
    chunks = [
        {"chunk_id": "c1", "document_id": "d1", "document_name": "a.pdf", "page_number": 1, "text": "plain text"},
        {"chunk_id": "c2", "document_id": "d1", "document_name": "a.pdf", "page_number": 4, "text": "[Structured Table 1]: ..."},
        {"chunk_id": "c3", "document_id": "d1", "document_name": "a.pdf", "page_number": 4, "text": "duplicate page"},
        {"chunk_id": "c4", "document_id": "d2", "document_name": "b.pdf", "page_number": 2, "text": "chart", "has_images": True},
        {"chunk_id": "c5", "document_id": "d2", "document_name": "b.pdf", "page_number": 6, "text": "plain text 2"},
    ]
    selected = visual_rag.select_visual_pages(chunks, max_pages=3)
    assert len(selected) == 3
    # Visually flagged pages come first, deduplicated
    assert selected[0] == ("d1", "a.pdf", 4)
    assert selected[1] == ("d2", "b.pdf", 2)
    assert selected[2] == ("d1", "a.pdf", 1)


def test_generate_visual_rag_answer_falls_back_none_on_error():
    fake_client = MagicMock()
    fake_client.models.generate_content.side_effect = RuntimeError("Vision API error")
    with patch.object(visual_rag, "_get_gemini_client", return_value=fake_client):
        result = visual_rag.generate_visual_rag_answer(
            "Explain this circuit",
            [{"text": "RLC circuit", "page_number": 2, "score": 0.9}],
            [("ece.pdf", 2, b"fake-jpeg")],
        )
    assert result is None


def test_send_message_skips_vision_for_text_only_query():
    from app.auth.dependencies import get_current_user
    from app.main import app

    app.dependency_overrides[get_current_user] = lambda: USER_ID
    client = TestClient(app)
    try:
        conv = {"id": CONV_ID, "user_id": USER_ID}
        doc = {
            "id": DOC_ID,
            "filename": "os.pdf",
            "status": "ready",
            "chroma_collection_id": "col-os",
            "storage_path": f"{USER_ID}/{DOC_ID}/os.pdf",
        }
        chunks = [{"chunk_id": "c1", "text": "Deadlock definition", "page_number": 1, "distance": 0.1, "score": 0.9}]
        fake_msg = {
            "id": "00000000-0000-0000-0000-000000000001",
            "conversation_id": CONV_ID,
            "role": "assistant",
            "content": "Text RAG answer",
            "tool_calls": None,
            "tool_results": {"retrieved_chunks": chunks},
            "created_at": "2026-12-22T00:00:00Z",
        }
        with (
            patch("app.routers.conversations.get_pool", return_value=MagicMock()),
            patch("app.routers.conversations.conv_repo.get_conversation", new=AsyncMock(return_value=conv)),
            patch("app.routers.conversations.msg_repo.list_messages", new=AsyncMock(return_value=[])),
            patch("app.routers.conversations.doc_repo.get_document", new=AsyncMock(return_value=doc)),
            patch("app.routers.conversations.collection_exists", return_value=True),
            patch("app.routers.conversations.embed_query", return_value=[0.1, 0.2]),
            patch("app.routers.conversations.query_collection_hybrid", return_value=chunks),
            patch("app.routers.conversations.download_storage_file") as mock_dl,
            patch("app.routers.conversations.generate_visual_rag_answer") as mock_vision,
            patch("app.routers.conversations.generate_rag_answer_langchain", return_value=("Text RAG answer", 50)) as mock_text,
            patch("app.routers.conversations.msg_repo.create_message", new=AsyncMock(return_value=fake_msg)),
            patch("app.routers.conversations.log_usage_event", new=AsyncMock()),
        ):
            res = client.post(
                f"/conversations/{CONV_ID}/messages",
                json={"content": "Define deadlock", "document_id": DOC_ID},
            )
        assert res.status_code == 200
        mock_dl.assert_not_called()
        mock_vision.assert_not_called()
        mock_text.assert_called_once()
    finally:
        app.dependency_overrides.clear()
