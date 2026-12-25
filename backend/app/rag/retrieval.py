import math
import re


def cosine_similarity(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


_WORD_RE = re.compile(r"[a-z0-9]+")


def _tokenize(text: str) -> set[str]:
    return set(_WORD_RE.findall(text.lower()))


def query_terms(query: str) -> set[str]:
    """The words keyword matching looks for."""
    return _tokenize(query)


def keyword_score(query: str, text: str) -> float:
    """Simple term-overlap score (fraction of query terms present in the
    text) - the "keyword" half of hybrid search, catching exact-term
    matches (names, codes, acronyms) that embedding similarity alone can
    under-weight."""
    query_terms = _tokenize(query)
    if not query_terms:
        return 0.0
    text_terms = _tokenize(text)
    overlap = len(query_terms & text_terms)
    return overlap / len(query_terms)


def semantic_search(query_embedding: list[float], chunks: list[dict]) -> list[dict]:
    """chunks: [{..., 'embedding': [...]}]. Returns chunks with a
    'semantic_score' field, sorted descending."""
    scored = [
        {**chunk, "semantic_score": cosine_similarity(query_embedding, chunk["embedding"])} for chunk in chunks
    ]
    return sorted(scored, key=lambda c: c["semantic_score"], reverse=True)


def hybrid_search(query: str, query_embedding: list[float], chunks: list[dict], alpha: float = 0.7) -> list[dict]:
    """Combines semantic similarity (weight alpha) with keyword overlap
    (weight 1-alpha) into one ranked list. alpha=1.0 is pure semantic,
    alpha=0.0 is pure keyword."""
    scored = []
    for chunk in chunks:
        semantic = cosine_similarity(query_embedding, chunk["embedding"])
        keyword = keyword_score(query, chunk["text"])
        combined = alpha * semantic + (1 - alpha) * keyword
        scored.append({**chunk, "semantic_score": semantic, "keyword_score": keyword, "combined_score": combined})
    return sorted(scored, key=lambda c: c["combined_score"], reverse=True)
