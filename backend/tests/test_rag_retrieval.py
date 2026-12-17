from app.rag.retrieval import cosine_similarity, hybrid_search, keyword_score, semantic_search


def test_cosine_similarity_identical_vectors_is_one():
    assert abs(cosine_similarity([1, 2, 3], [1, 2, 3]) - 1.0) < 1e-9


def test_cosine_similarity_orthogonal_vectors_is_zero():
    assert abs(cosine_similarity([1, 0], [0, 1])) < 1e-9


def test_cosine_similarity_handles_zero_vector():
    assert cosine_similarity([0, 0], [1, 1]) == 0.0


def test_keyword_score_full_overlap():
    assert keyword_score("revenue region", "the revenue by region was high") == 1.0


def test_keyword_score_partial_overlap():
    score = keyword_score("revenue profit", "revenue was high this quarter")
    assert score == 0.5


def test_keyword_score_empty_query():
    assert keyword_score("", "anything") == 0.0


def test_semantic_search_ranks_closer_vector_higher():
    chunks = [
        {"id": "a", "text": "a", "embedding": [1, 0]},
        {"id": "b", "text": "b", "embedding": [0, 1]},
    ]
    ranked = semantic_search([0.9, 0.1], chunks)
    assert ranked[0]["id"] == "a"
    assert ranked[0]["semantic_score"] > ranked[1]["semantic_score"]


def test_hybrid_search_combines_both_signals():
    chunks = [
        # Semantically close but no keyword overlap
        {"id": "semantic_only", "text": "completely unrelated words here", "embedding": [1, 0]},
        # Semantically far but exact keyword match
        {"id": "keyword_only", "text": "quarterly revenue report", "embedding": [0, 1]},
    ]
    query_embedding = [1, 0]
    pure_semantic = hybrid_search("quarterly revenue report", query_embedding, chunks, alpha=1.0)
    assert pure_semantic[0]["id"] == "semantic_only"

    pure_keyword = hybrid_search("quarterly revenue report", query_embedding, chunks, alpha=0.0)
    assert pure_keyword[0]["id"] == "keyword_only"
