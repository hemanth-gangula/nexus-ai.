from functools import lru_cache

from app.core.config import get_settings
from app.rag.embeddings import model_cache_dir, uses_int8

# The ms-marco MiniLM cross-encoder through ONNX Runtime (fastembed): the
# same scores as the sentence-transformers CrossEncoder, without PyTorch.
RERANKER_MODEL_NAME = "Xenova/ms-marco-MiniLM-L-6-v2"
INT8_RERANKER_MODEL = "nexus/ms-marco-MiniLM-L-6-v2-int8"


@lru_cache
def get_reranker_model():
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    name = RERANKER_MODEL_NAME
    if uses_int8():  # see RAG_MODEL_PRECISION in app/rag/embeddings.py
        from fastembed.common.model_description import ModelSource

        if not any(m["model"] == INT8_RERANKER_MODEL for m in TextCrossEncoder.list_supported_models()):
            TextCrossEncoder.add_custom_model(
                INT8_RERANKER_MODEL,
                sources=ModelSource(hf="Xenova/ms-marco-MiniLM-L-6-v2"),
                model_file="onnx/model_quantized.onnx",
            )
        name = INT8_RERANKER_MODEL
    # Local model - no API key required. Per spec: "use a cross-encoder
    # reranker where practical" - it runs fully offline once downloaded.
    return TextCrossEncoder(name, cache_dir=model_cache_dir(), threads=get_settings().rag_model_threads or None)


def rerank(query: str, candidate_texts: list[str]) -> list[float]:
    """Returns a relevance score per candidate, in the same order as
    candidate_texts - higher is more relevant. The caller re-sorts."""
    if not candidate_texts:
        return []
    scores = get_reranker_model().rerank(query, candidate_texts, batch_size=32)
    return [float(s) for s in scores]
