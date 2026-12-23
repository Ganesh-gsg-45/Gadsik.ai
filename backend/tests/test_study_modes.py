"""
Tests for BTech Exam Answer Mode & Active Study Mode (Quiz / Viva).

Run locally:
    pytest backend/tests/test_study_modes.py -v
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.rag.langchain_rag import get_study_mode_instruction
from app.schemas.message import MessageCreate

USER_ID = "11111111-1111-1111-1111-111111111111"
CONV_ID = "22222222-2222-2222-2222-222222222222"
DOC_ID = "33333333-3333-3333-3333-333333333333"


def test_study_mode_schema_validation():
    assert MessageCreate(content="Explain deadlock").study_mode == "normal"
    for mode in ("normal", "2marks", "5marks", "10marks", "quiz"):
        assert MessageCreate(content="Q", study_mode=mode).study_mode == mode

    with pytest.raises(ValidationError):
        MessageCreate(content="Q", study_mode="hack_prompt")


def test_study_mode_instructions_content():
    assert get_study_mode_instruction("normal") == ""
    assert "2-Mark" in get_study_mode_instruction("2marks")
    assert "5-Mark" in get_study_mode_instruction("5marks")
    assert "10-Mark" in get_study_mode_instruction("10marks")
    assert "MCQs" in get_study_mode_instruction("quiz")
    assert "Viva" in get_study_mode_instruction("quiz")


def test_send_message_forwards_study_mode():
    from app.auth.dependencies import get_current_user
    from app.main import app

    app.dependency_overrides[get_current_user] = lambda: USER_ID
    client = TestClient(app)
    try:
        conv = {"id": CONV_ID, "user_id": USER_ID}
        doc = {
            "id": DOC_ID,
            "filename": "dbms.pdf",
            "status": "ready",
            "chroma_collection_id": "col-dbms",
            "storage_path": f"{USER_ID}/{DOC_ID}/dbms.pdf",
        }
        chunks = [{"chunk_id": "c1", "text": "BCNF definition", "page_number": 2, "distance": 0.1, "score": 0.9}]
        fake_msg = {
            "id": "00000000-0000-0000-0000-000000000001",
            "conversation_id": CONV_ID,
            "role": "assistant",
            "content": "10-mark formatted answer",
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
            patch("app.routers.conversations.generate_rag_answer_langchain", return_value=("10-mark formatted answer", 90)) as mock_gen,
            patch("app.routers.conversations.msg_repo.create_message", new=AsyncMock(return_value=fake_msg)),
            patch("app.routers.conversations.log_usage_event", new=AsyncMock()),
        ):
            res = client.post(
                f"/conversations/{CONV_ID}/messages",
                json={"content": "Explain BCNF", "document_id": DOC_ID, "study_mode": "10marks"},
            )
        assert res.status_code == 200
        assert mock_gen.call_args.kwargs["study_mode"] == "10marks"
    finally:
        app.dependency_overrides.clear()
