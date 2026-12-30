"""Downloads the RAG models (embedding and reranker, full and int8) into
FASTEMBED_CACHE_PATH. The Docker image runs this at build time, so a new
container never fetches models while serving.

    python -m app.rag.download_models
"""

from app.core.config import get_settings
from app.rag import embeddings, reranker


def main() -> None:
    settings = get_settings()
    for precision in ("full", "int8"):
        settings.rag_model_precision = precision
        embeddings.get_embedding_model.cache_clear()
        reranker.get_reranker_model.cache_clear()
        vector = embeddings.embed_query("warm up")
        score = reranker.rerank("warm up", ["warm up"])[0]
        print(f"{precision}: embedding {len(vector)} dims, reranker score {score:.2f}")


if __name__ == "__main__":
    main()
