"""Retrieval evaluation: how well search finds the passages that answer
a question, measured against questions labelled by the organization.

A test question names a phrase that the right passage contains (and
optionally the document it's in). Every passage containing that phrase
counts as relevant, so the labels keep working when retrieval changes
and can mark passages that search currently misses."""

import math
import re
from collections.abc import Callable

from app.rag.retrieval import hybrid_search

# The retrieval strategies compared. "hybrid_rerank" is what search and
# "Ask your documents" use; the others show what each part contributes.
MODES: dict[str, str] = {
    "semantic": "Meaning only (embeddings)",
    "keyword": "Keywords only",
    "hybrid": "Hybrid (70% meaning, 30% keywords)",
    "hybrid_rerank": "Hybrid + reranker (used by search)",
}
PRODUCTION_MODE = "hybrid_rerank"

_SPACE_RE = re.compile(r"\s+")


def normalize(text: str) -> str:
    return _SPACE_RE.sub(" ", text).strip().lower()


def chunk_key(chunk: dict) -> str:
    return f"{chunk['document_id']}:{chunk['chunk_index']}"


def relevant_keys(chunks: list[dict], expected_text: str, document_id: str | None = None) -> set[str]:
    phrase = normalize(expected_text)
    if not phrase:
        return set()
    return {
        chunk_key(c)
        for c in chunks
        if (document_id is None or c["document_id"] == document_id) and phrase in normalize(c["text"])
    }


def candidate_pool_size(top_k: int) -> int:
    return max(top_k * 4, 10)


def rank(
    mode: str,
    query: str,
    query_embedding: list[float],
    chunks: list[dict],
    top_k: int,
    rerank_fn: Callable[[str, list[str]], list[float]] | None = None,
) -> list[dict]:
    """Ranked chunks for one strategy. With a reranker, the hybrid ranking
    gives a wider candidate pool that the cross-encoder re-sorts - the same
    steps as RagService.search."""
    if mode == "semantic":
        return hybrid_search(query, query_embedding, chunks, alpha=1.0)
    if mode == "keyword":
        return hybrid_search(query, query_embedding, chunks, alpha=0.0)
    ranked = hybrid_search(query, query_embedding, chunks)
    if mode == "hybrid":
        return ranked
    if mode == "hybrid_rerank":
        pool = ranked[: candidate_pool_size(top_k)]
        if rerank_fn is not None and len(pool) > 1:
            scores = rerank_fn(query, [c["text"] for c in pool])
            for chunk, score in zip(pool, scores):
                chunk["rerank_score"] = score
            pool.sort(key=lambda c: c["rerank_score"], reverse=True)
        return pool
    raise ValueError(f"Unknown retrieval mode '{mode}'")


def score_ranking(ranked_keys: list[str], relevant: set[str], k: int) -> dict:
    """Standard binary-relevance metrics for one question's ranking."""
    top = ranked_keys[:k]
    hits = [key in relevant for key in top]
    first = next((i + 1 for i, key in enumerate(ranked_keys) if key in relevant), None)
    dcg = sum(1 / math.log2(i + 2) for i, hit in enumerate(hits) if hit)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(len(relevant), k)))
    return {
        "hit": any(hits),
        "recall": sum(hits) / len(relevant),
        "precision": sum(hits) / k,
        "reciprocal_rank": 1 / first if first and first <= k else 0.0,
        "ndcg": dcg / ideal if ideal else 0.0,
        "first_relevant_rank": first,
    }


METRICS = ("hit_rate", "recall", "precision", "mrr", "ndcg")


def evaluate(
    cases: list[dict],
    chunks: list[dict],
    k: int,
    embed_fn: Callable[[list[str]], list[list[float]]],
    rerank_fn: Callable[[str, list[str]], list[float]] | None,
) -> dict:
    """cases: [{id, question, expected_text, document_id}]. Cases with no
    matching passage are reported but left out of the averages."""
    labelled = [(case, relevant_keys(chunks, case["expected_text"], case.get("document_id"))) for case in cases]
    scorable = [(case, rel) for case, rel in labelled if rel]
    embeddings = embed_fn([case["question"] for case, _ in scorable]) if scorable else []
    names = {chunk_key(c): (c["document_name"], c["chunk_index"], c.get("page_number")) for c in chunks}

    totals = {mode: dict.fromkeys(METRICS, 0.0) for mode in MODES}
    case_results = []
    for (case, rel), embedding in zip(scorable, embeddings):
        per_mode = {}
        top_production = []
        for mode in MODES:
            ranked = rank(mode, case["question"], embedding, chunks, k, rerank_fn)
            keys = [chunk_key(c) for c in ranked]
            s = score_ranking(keys, rel, k)
            per_mode[mode] = s
            t = totals[mode]
            t["hit_rate"] += s["hit"]
            t["recall"] += s["recall"]
            t["precision"] += s["precision"]
            t["mrr"] += s["reciprocal_rank"]
            t["ndcg"] += s["ndcg"]
            if mode == PRODUCTION_MODE:
                top_production = [
                    {
                        "document_name": names[key][0],
                        "chunk_index": names[key][1],
                        "page_number": names[key][2],
                        "relevant": key in rel,
                    }
                    for key in keys[:k]
                ]
        case_results.append(
            {
                "case_id": case["id"],
                "question": case["question"],
                "expected_text": case["expected_text"],
                "relevant_passages": len(rel),
                "modes": per_mode,
                "retrieved": top_production,
            }
        )
    for case, rel in labelled:
        if not rel:
            case_results.append(
                {
                    "case_id": case["id"],
                    "question": case["question"],
                    "expected_text": case["expected_text"],
                    "relevant_passages": 0,
                    "modes": {},
                    "retrieved": [],
                }
            )

    n = len(scorable)
    summary = {
        mode: {metric: round(value / n, 4) if n else None for metric, value in t.items()} for mode, t in totals.items()
    }
    return {
        "k": k,
        "cases_scored": n,
        "cases_skipped": len(cases) - n,
        "summary": summary,
        "cases": case_results,
    }
