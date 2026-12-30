import os
from functools import lru_cache

import numpy as np

from app.core.config import get_settings

# all-MiniLM-L6-v2 run through ONNX Runtime (fastembed) instead of PyTorch:
# the same weights and the same vectors (checked: cosine 1.0 against
# sentence-transformers), at a fraction of the memory. Stored vectors stay valid.
EMBEDDING_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_DIMENSIONS = 384

# RAG_MODEL_PRECISION=int8 uses the 8-bit (quantized) export of the same
# model instead: about half the memory, for servers with 512 MB. Its vectors
# are ~0.99 cosine to the full model's and ranked the test passages the same.
# Use one precision per database: vectors from the two are close, not equal.
INT8_EMBEDDING_MODEL = "nexus/all-MiniLM-L6-v2-int8"


def model_cache_dir() -> str | None:
    """Where the ONNX models are kept. The Docker image downloads them at
    build time into FASTEMBED_CACHE_PATH, so a fresh container starts
    without fetching anything."""
    return os.environ.get("FASTEMBED_CACHE_PATH") or None


def uses_int8() -> bool:
    return get_settings().rag_model_precision == "int8"


@lru_cache
def get_embedding_model():
    # Imported here: loading ONNX Runtime is only paid by processes that embed.
    from fastembed import TextEmbedding

    name = EMBEDDING_MODEL_NAME
    if uses_int8():
        from fastembed.common.model_description import ModelSource, PoolingType

        if not any(m["model"] == INT8_EMBEDDING_MODEL for m in TextEmbedding.list_supported_models()):
            TextEmbedding.add_custom_model(
                INT8_EMBEDDING_MODEL,
                pooling=PoolingType.MEAN,
                normalization=True,
                sources=ModelSource(hf="Xenova/all-MiniLM-L6-v2"),
                dim=EMBEDDING_DIMENSIONS,
                model_file="onnx/model_quantized.onnx",
            )
        name = INT8_EMBEDDING_MODEL
    # Local model - no API key required, runs entirely on this machine.
    # Cached so the model load happens once per process, not per request.
    return TextEmbedding(name, cache_dir=model_cache_dir(), threads=get_settings().rag_model_threads or None)


def embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    vectors = np.array(list(get_embedding_model().embed(texts, batch_size=32)), dtype=np.float32)
    # Unit length, as before, so dot product = cosine similarity.
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    vectors = vectors / np.where(norms == 0, 1, norms)
    return vectors.tolist()


def embed_query(query: str) -> list[float]:
    return embed_texts([query])[0]
