"""
Lightweight RAG Retrieval Evaluation Harness for BTech Study Copilot.

Computes:
  - Hit Rate@k (fraction of queries where an expected page appears in top-k)
  - MRR (Mean Reciprocal Rank of the first relevant retrieved chunk)
  - Keyword Recall@k (fraction of expected technical terms covered by top-k)

Run standalone (no API keys required — evaluates BM25 / RRF offline):
    python -m eval.rag_eval   (from inside backend/)
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from app.rag.hybrid_search import BM25Index


def evaluate_retrieval(
    dataset: list[dict[str, Any]],
    retrieve_fn: Callable[[str, int], list[dict[str, Any]]],
    k: int = 5,
) -> dict[str, float]:
    """Evaluates any retrieval function returning chunks with `page_number` and `text`."""
    if not dataset:
        return {"hit_rate_at_k": 0.0, "mrr": 0.0, "keyword_recall": 0.0, "queries": 0}

    hits = 0
    rr_sum = 0.0
    kw_recall_sum = 0.0

    for item in dataset:
        expected_pages = set(item.get("expected_pages", []))
        expected_kws = [w.lower() for w in item.get("expected_keywords", [])]
        results = retrieve_fn(item["question"], k)[:k]

        # Hit Rate@k and MRR by expected page
        first_rank = None
        for rank, chunk in enumerate(results, start=1):
            if chunk.get("page_number") in expected_pages:
                first_rank = rank
                break

        if first_rank is not None:
            hits += 1
            rr_sum += 1.0 / first_rank

        # Keyword recall across top-k retrieved text
        combined = " ".join(c.get("text", "").lower() for c in results)
        if expected_kws:
            matched = sum(1 for kw in expected_kws if kw in combined)
            kw_recall_sum += matched / len(expected_kws)
        else:
            kw_recall_sum += 1.0

    n = len(dataset)
    return {
        "queries": n,
        "hit_rate_at_k": round(hits / n, 4),
        "mrr": round(rr_sum / n, 4),
        "keyword_recall": round(kw_recall_sum / n, 4),
    }


def _demo_corpus() -> list[dict[str, Any]]:
    return [
        {"chunk_id": "1", "page_number": 2, "text": "BCNF (Boyce-Codd Normal Form) removes redundancy caused by functional dependencies."},
        {"chunk_id": "2", "page_number": 3, "text": "Deadlock occurs when the four Coffman conditions hold: mutual exclusion, hold and wait, no preemption, circular wait."},
        {"chunk_id": "3", "page_number": 4, "text": "A K-map (Karnaugh map) groups adjacent minterms to simplify Boolean expressions."},
        {"chunk_id": "4", "page_number": 5, "text": "Bellman-Ford computes single-source shortest paths and handles negative edge weights."},
        {"chunk_id": "5", "page_number": 6, "text": "TCP three-way handshake establishes a connection using SYN, SYN-ACK, and ACK packets."},
    ]


def main() -> None:
    golden_path = Path(__file__).parent / "btech_golden_set.json"
    dataset = json.loads(golden_path.read_text(encoding="utf-8"))
    index = BM25Index(_demo_corpus())
    metrics = evaluate_retrieval(dataset, lambda q, top_k: index.search(q, top_k=top_k), k=3)
    print(f"RAG Eval (BM25 baseline, k=3): {metrics}")


if __name__ == "__main__":
    main()
