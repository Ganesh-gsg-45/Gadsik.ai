"""
Hybrid Search module: Okapi BM25 + Dense Retrieval via Reciprocal Rank Fusion (RRF).

Zero extra heavy dependencies — uses stdlib `math`, `re`, and `collections`.
Indexes are cached in memory per collection and invalidated whenever the
collection's chunk count changes or `invalidate_bm25_cache()` is called.
"""

from __future__ import annotations

import logging
import math
import re
import threading
from collections import Counter
from typing import Any

logger = logging.getLogger(__name__)

# Technical tokenizer keeps acronyms, hyphenated terms (k-map), and alphanumeric tokens (3nf, ipv6)
_TOKEN_RE = re.compile(r"[a-zA-Z0-9]+(?:[-_][a-zA-Z0-9]+)*")

_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "he",
    "in", "is", "it", "its", "of", "on", "or", "that", "the", "to", "was", "were",
    "will", "with", "what", "which", "who", "whom", "this", "these", "those",
    "can", "could", "should", "would", "do", "does", "did", "have", "had",
    "explain", "define", "describe", "tell", "me", "about", "give", "show",
})


def tokenize_technical(text: str) -> list[str]:
    """
    Tokenizes text while preserving BTech/engineering terms like `k-map`, `bcnf`,
    `3nf`, `ipv6`, and `http`. Drops common English stopwords and 1-char noise.
    """
    if not text:
        return []
    tokens: list[str] = []
    for raw in _TOKEN_RE.findall(text.lower()):
        # Keep hyphenated term AND its sub-parts so "k-map" matches both "k-map" and "map"
        if "-" in raw or "_" in raw:
            if len(raw) >= 2:
                tokens.append(raw)
            for part in re.split(r"[-_]+", raw):
                if len(part) >= 2 and part not in _STOPWORDS:
                    tokens.append(part)
        elif len(raw) >= 2 and raw not in _STOPWORDS:
            tokens.append(raw)
    return tokens


class BM25Index:
    """Lightweight Okapi BM25 index (k1=1.5, b=0.75) over a collection's chunks."""

    def __init__(self, chunks: list[dict[str, Any]], k1: float = 1.5, b: float = 0.75):
        self.chunks = chunks
        self.k1 = k1
        self.b = b
        self.n_docs = len(chunks)
        self.doc_freqs: Counter[str] = Counter()
        self.term_freqs: list[Counter[str]] = []
        self.doc_lens: list[int] = []

        total_len = 0
        for chunk in chunks:
            tokens = tokenize_technical(chunk.get("text", ""))
            tf = Counter(tokens)
            self.term_freqs.append(tf)
            doc_len = len(tokens)
            self.doc_lens.append(doc_len)
            total_len += doc_len
            for term in tf:
                self.doc_freqs[term] += 1

        self.avg_dl = (total_len / self.n_docs) if self.n_docs > 0 else 0.0
        self.idf: dict[str, float] = {}
        for term, df in self.doc_freqs.items():
            # Standard Lucene/Robertson BM25 IDF (non-negative)
            self.idf[term] = math.log(1.0 + (self.n_docs - df + 0.5) / (df + 0.5))

    def search(self, query_text: str, top_k: int = 20) -> list[dict[str, Any]]:
        """Returns up to `top_k` chunks with BM25 score > 0, sorted descending."""
        if self.n_docs == 0 or self.avg_dl == 0.0:
            return []

        q_tokens = tokenize_technical(query_text)
        if not q_tokens:
            return []

        # Deduplicate query terms while preserving order for scoring stability
        unique_q = list(dict.fromkeys(q_tokens))
        scores: list[tuple[float, int]] = []

        for idx in range(self.n_docs):
            tf = self.term_freqs[idx]
            dl = self.doc_lens[idx]
            denom_base = self.k1 * (1.0 - self.b + self.b * (dl / self.avg_dl))
            score = 0.0
            for term in unique_q:
                freq = tf.get(term, 0)
                if freq > 0:
                    idf = self.idf.get(term, 0.0)
                    score += idf * ((freq * (self.k1 + 1.0)) / (freq + denom_base))
            if score > 0.0:
                scores.append((score, idx))

        scores.sort(key=lambda item: item[0], reverse=True)
        results: list[dict[str, Any]] = []
        for bm25_score, idx in scores[:top_k]:
            chunk = self.chunks[idx]
            results.append({
                "chunk_id": chunk["chunk_id"],
                "text": chunk["text"],
                "page_number": chunk.get("page_number", 1),
                "chunk_index": chunk.get("chunk_index", idx),
                "bm25_score": round(bm25_score, 4),
            })
        return results


_cache_lock = threading.Lock()
_bm25_cache: dict[str, tuple[int, BM25Index]] = {}


def get_or_build_bm25_index(
    collection_name: str,
    chunks: list[dict[str, Any]],
    chunk_count: int,
) -> BM25Index:
    """Returns a cached BM25Index when chunk_count matches; rebuilds otherwise."""
    with _cache_lock:
        cached = _bm25_cache.get(collection_name)
        if cached is not None and cached[0] == chunk_count:
            return cached[1]

    index = BM25Index(chunks)
    with _cache_lock:
        _bm25_cache[collection_name] = (chunk_count, index)
    logger.debug("[BM25] Built index for collection=%s (%d chunks)", collection_name, chunk_count)
    return index


def get_cached_bm25_index(collection_name: str, chunk_count: int) -> BM25Index | None:
    """Returns cached index if present and fresh, else None (avoids loading all chunks unnecessarily)."""
    with _cache_lock:
        cached = _bm25_cache.get(collection_name)
        if cached is not None and cached[0] == chunk_count:
            return cached[1]
    return None


def invalidate_bm25_cache(collection_name: str) -> None:
    """Removes a collection's cached BM25 index after upsert/delete."""
    with _cache_lock:
        _bm25_cache.pop(collection_name, None)


def reciprocal_rank_fusion(
    dense_results: list[dict[str, Any]],
    bm25_results: list[dict[str, Any]],
    rrf_k: int = 60,
    dense_weight: float = 1.0,
    bm25_weight: float = 1.0,
    top_k: int = 6,
) -> list[dict[str, Any]]:
    """
    Combines dense vector results and BM25 lexical results using
    Reciprocal Rank Fusion (FULL OUTER union):

        rrf_score(d) = dense_weight / (rrf_k + dense_rank)
                     + bm25_weight  / (rrf_k + bm25_rank)

    Chunks matched by ONLY BM25 (exact acronyms, formulas, codes) are still
    included so semantic blind spots do not drop relevant passages.
    """
    fused: dict[str, dict[str, Any]] = {}

    for rank, item in enumerate(dense_results, start=1):
        cid = str(item["chunk_id"])
        entry = fused.setdefault(cid, {
            **item,
            "rrf_score": 0.0,
            "dense_rank": None,
            "bm25_rank": None,
            "bm25_score": 0.0,
        })
        entry["dense_rank"] = rank
        entry["rrf_score"] += dense_weight / (rrf_k + rank)

    for rank, item in enumerate(bm25_results, start=1):
        cid = str(item["chunk_id"])
        if cid not in fused:
            fused[cid] = {
                "chunk_id": cid,
                "text": item["text"],
                "page_number": item.get("page_number", 1),
                "chunk_index": item.get("chunk_index", 0),
                "distance": 1.0,
                "score": 0.0,
                "rrf_score": 0.0,
                "dense_rank": None,
                "bm25_rank": None,
                "bm25_score": 0.0,
            }
        entry = fused[cid]
        entry["bm25_rank"] = rank
        entry["bm25_score"] = item.get("bm25_score", 0.0)
        entry["rrf_score"] += bm25_weight / (rrf_k + rank)

    ranked = sorted(
        fused.values(),
        key=lambda c: (-c["rrf_score"], -(c.get("score") or 0.0), c.get("distance", 1.0)),
    )

    # Max possible RRF score for a #1 hit in both lists — used to compute a
    # clean [0, 1] display score only when dense score is missing (BM25-only hit).
    max_rrf = (dense_weight + bm25_weight) / (rrf_k + 1)

    output: list[dict[str, Any]] = []
    for entry in ranked[:top_k]:
        in_dense = entry["dense_rank"] is not None
        in_bm25 = entry["bm25_rank"] is not None
        if in_dense and in_bm25:
            entry["retrieval_method"] = "hybrid"
        elif in_dense:
            entry["retrieval_method"] = "dense"
        else:
            entry["retrieval_method"] = "bm25"
            # Give BM25-only hits a sensible display match score scaled by RRF
            entry["score"] = round(min(1.0, entry["rrf_score"] / max_rrf), 4)
        entry["rrf_score"] = round(entry["rrf_score"], 6)
        output.append(entry)

    return output
