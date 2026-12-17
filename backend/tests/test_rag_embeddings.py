"""These tests use the REAL local sentence-transformers model (no API key
required - it runs entirely on this machine). Confirmed working in this
environment before this module was built. Marked slow-ish since the first
call loads the model from disk."""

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
