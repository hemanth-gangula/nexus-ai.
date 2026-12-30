"""These tests use the REAL local models (all-MiniLM-L6-v2 and the ms-marco
cross-encoder through ONNX Runtime; no API key required - they run entirely
on this machine). Confirmed working in this
environment before this module was built. Marked slow-ish since the first
call loads the model from disk."""

import numpy as np
import pytest

from app.core.config import Settings, get_settings
from app.rag import embeddings, reranker
from app.rag.embeddings import EMBEDDING_DIMENSIONS, embed_query, embed_texts
from app.rag.reranker import rerank
from app.rag.retrieval import cosine_similarity


def test_embed_texts_returns_correct_dimensionality():
    vectors = embed_texts(["hello world", "goodbye world"])
    assert len(vectors) == 2
    assert len(vectors[0]) == EMBEDDING_DIMENSIONS


def test_embed_texts_empty_list_returns_empty():
    assert embed_texts([]) == []


def test_semantically_similar_sentences_have_higher_similarity_than_unrelated_ones():
    a, b, c = embed_texts(
        [
            "The quarterly revenue increased significantly this year.",
            "Revenue grew a lot in this quarter.",
            "The chef prepared a delicious pasta dish.",
        ]
    )
    similar_pair_score = cosine_similarity(a, b)
    unrelated_pair_score = cosine_similarity(a, c)
    assert similar_pair_score > unrelated_pair_score


def test_embed_query_matches_embed_texts_single_item():
    query_vec = embed_query("test query")
    batch_vec = embed_texts(["test query"])[0]
    assert query_vec == batch_vec


def test_reranker_scores_relevant_text_higher_than_irrelevant_text():
    query = "What was the company's revenue this quarter?"
    candidates = [
        "The company's revenue this quarter was $5 million, up 10% year over year.",
        "The weather today is sunny with a light breeze.",
    ]
    scores = rerank(query, candidates)
    assert scores[0] > scores[1]


def test_reranker_empty_candidates_returns_empty():
    assert rerank("anything", []) == []


def test_vectors_are_unit_length():
    for vector in embed_texts(["a short one", "a somewhat longer sentence about revenue and returns"]):
        assert abs(np.linalg.norm(vector) - 1) < 1e-4


@pytest.fixture
def int8_models(monkeypatch):
    """RAG_MODEL_PRECISION=int8 for one test, with fresh model caches."""
    monkeypatch.setattr(get_settings(), "rag_model_precision", "int8")
    embeddings.get_embedding_model.cache_clear()
    reranker.get_reranker_model.cache_clear()
    yield
    monkeypatch.undo()
    embeddings.get_embedding_model.cache_clear()
    reranker.get_reranker_model.cache_clear()


def test_int8_models_match_the_full_ones(int8_models):
    texts = [
        "Our refund policy allows returns within 30 days.",
        "Total revenue rose 12% in Q3, driven by the East region.",
        "The office is closed on public holidays.",
    ]
    query = "How long do customers have to return an item?"
    quantized = embed_texts(texts)
    quantized_scores = rerank(query, texts)
    get_settings().rag_model_precision = "full"
    embeddings.get_embedding_model.cache_clear()
    reranker.get_reranker_model.cache_clear()
    full = embed_texts(texts)
    full_scores = rerank(query, texts)

    assert len(quantized[0]) == EMBEDDING_DIMENSIONS
    for q, f in zip(quantized, full):
        assert cosine_similarity(q, f) > 0.98
    # The same passage is the best match either way.
    assert int(np.argmax(quantized_scores)) == int(np.argmax(full_scores)) == 0


def test_rag_model_precision_is_checked():
    with pytest.raises(ValueError, match="RAG_MODEL_PRECISION must be full or int8"):
        Settings(RAG_MODEL_PRECISION="fp16")
    assert Settings(RAG_MODEL_PRECISION=" INT8 ").rag_model_precision == "int8"
