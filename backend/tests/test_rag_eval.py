"""
Tests for the offline RAG Evaluation Harness (backend/eval/rag_eval.py).

Run locally:
    pytest backend/tests/test_rag_eval.py -v
"""

from __future__ import annotations

import json
from pathlib import Path

from app.rag.hybrid_search import BM25Index
from eval.rag_eval import _demo_corpus, evaluate_retrieval


def test_rag_eval_bm25_baseline_hits_all_golden_queries():
    golden_path = Path(__file__).resolve().parent.parent / "eval" / "btech_golden_set.json"
    dataset = json.loads(golden_path.read_text(encoding="utf-8"))
    index = BM25Index(_demo_corpus())

    metrics = evaluate_retrieval(dataset, lambda q, k: index.search(q, top_k=k), k=3)
    assert metrics["queries"] == 5
    assert metrics["hit_rate_at_k"] == 1.0
    assert metrics["mrr"] == 1.0
    assert metrics["keyword_recall"] >= 0.9


def test_rag_eval_handles_empty_dataset():
    metrics = evaluate_retrieval([], lambda _q, _k: [], k=3)
    assert metrics == {"hit_rate_at_k": 0.0, "mrr": 0.0, "keyword_recall": 0.0, "queries": 0}
