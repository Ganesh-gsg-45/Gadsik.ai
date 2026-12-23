"""
Tests for the PYQ Analyzer (backend/app/rag/pyq_analyzer.py + /documents/analyze-pyq).

Run locally:
    pytest backend/tests/test_pyq_analyzer.py -v
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.rag.pyq_analyzer import build_pyq_prompt
from app.routers.documents import PYQAnalyzeRequest

USER_ID = "11111111-1111-1111-1111-111111111111"
SYL_ID = "22222222-2222-2222-2222-222222222222"
PYQ1_ID = "33333333-3333-3333-3333-333333333333"
PYQ2_ID = "44444444-4444-4444-4444-444444444444"


def test_pyq_request_bounds_and_uuid_validation():
    req = PYQAnalyzeRequest(syllabus_document_id=SYL_ID, pyq_document_ids=[PYQ1_ID, PYQ2_ID])
    assert len(req.pyq_document_ids) == 2

    with pytest.raises(ValidationError):
        PYQAnalyzeRequest(pyq_document_ids=[])

    with pytest.raises(ValidationError):
        PYQAnalyzeRequest(pyq_document_ids=[PYQ1_ID] * 6)

    with pytest.raises(ValidationError):
        PYQAnalyzeRequest(pyq_document_ids=["not-a-uuid"])


def test_build_pyq_prompt_flags_truncation():
    syl = {"filename": "syllabus.pdf", "full_text": "S" * 15000}
    pyqs = [{"filename": "pyq_2024.pdf", "full_text": "Q1. Explain deadlock. (10M)"}]
    prompt, truncated = build_pyq_prompt(syl, pyqs)
    assert truncated is True
    assert "<syllabus_content>" in prompt
    assert "<pyq_content>" in prompt


def test_analyze_pyq_endpoint_denies_cross_user_doc():
    from app.auth.dependencies import get_current_user
    from app.main import app

    app.dependency_overrides[get_current_user] = lambda: USER_ID
    client = TestClient(app)
    try:
        with (
            patch("app.routers.documents.get_pool", return_value=MagicMock()),
            patch("app.routers.documents.doc_repo.get_document", new=AsyncMock(return_value=None)),
        ):
            res = client.post(
                "/documents/analyze-pyq",
                json={"pyq_document_ids": [PYQ1_ID]},
            )
        assert res.status_code == 404
        assert "PYQ document not found" in res.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_analyze_pyq_endpoint_returns_report():
    from app.auth.dependencies import get_current_user
    from app.main import app

    app.dependency_overrides[get_current_user] = lambda: USER_ID
    client = TestClient(app)
    try:
        syl = {"id": SYL_ID, "filename": "os_syllabus.pdf", "status": "ready", "full_text": "Unit 3: Deadlocks"}
        p1 = {"id": PYQ1_ID, "filename": "os_2023.pdf", "status": "ready", "full_text": "Q1: Define deadlock (10M)"}
        p2 = {"id": PYQ2_ID, "filename": "os_2024.pdf", "status": "ready", "full_text": "Q2: Explain deadlock recovery (10M)"}

        def fake_get(_pool, doc_id, _uid):
            return {SYL_ID: syl, PYQ1_ID: p1, PYQ2_ID: p2}.get(doc_id)

        with (
            patch("app.routers.documents.get_pool", return_value=MagicMock()),
            patch("app.routers.documents.doc_repo.get_document", new=AsyncMock(side_effect=fake_get)),
            patch(
                "app.routers.documents.analyze_pyq_documents",
                return_value=("| Topic | Priority |\n| Deadlocks | High |", 320, False),
            ),
            patch("app.routers.documents.log_usage_event", new=AsyncMock()),
        ):
            res = client.post(
                "/documents/analyze-pyq",
                json={"syllabus_document_id": SYL_ID, "pyq_document_ids": [PYQ1_ID, PYQ2_ID]},
            )

        assert res.status_code == 200
        body = res.json()
        assert body["syllabus_filename"] == "os_syllabus.pdf"
        assert body["pyq_filenames"] == ["os_2023.pdf", "os_2024.pdf"]
        assert body["tokens_used"] == 320
        assert body["truncated"] is False
        assert "Deadlocks" in body["analysis"]
    finally:
        app.dependency_overrides.clear()
