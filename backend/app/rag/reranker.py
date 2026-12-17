from functools import lru_cache

from sentence_transformers import CrossEncoder

RERANKER_MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"


@lru_cache
def get_reranker_model() -> CrossEncoder:
    # Local model - no API key required. Per spec: "use a cross-encoder
    # reranker where practical" - it's practical here since it runs fully
    # offline and this environment has verified network access to fetch it.
    return CrossEncoder(RERANKER_MODEL_NAME)


def rerank(query: str, candidate_texts: list[str]) -> list[float]:
    """Returns a relevance score per candidate, in the same order as
    candidate_texts - higher is more relevant. The caller re-sorts."""
    if not candidate_texts:
        return []
    model = get_reranker_model()
    pairs = [(query, text) for text in candidate_texts]
    scores = model.predict(pairs)
    return [float(s) for s in scores]
