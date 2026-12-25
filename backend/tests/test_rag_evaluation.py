"""Retrieval evaluation: metric maths, and the evaluation API on real documents."""

import math

import pytest

from app.rag.evaluation import evaluate, relevant_keys, score_ranking
from tests.org_helpers import add_member, auth, register


def test_metrics_for_a_known_ranking():
    # Relevant: a and c. Ranked: b, a, d, c.
    s = score_ranking(["b", "a", "d", "c"], {"a", "c"}, k=3)
    assert s["hit"] is True
    assert s["recall"] == 0.5  # a found, c is 4th
    assert s["precision"] == pytest.approx(1 / 3)
    assert s["reciprocal_rank"] == 0.5
    assert s["first_relevant_rank"] == 2
    ideal = 1 + 1 / math.log2(3)
    assert s["ndcg"] == pytest.approx((1 / math.log2(3)) / ideal)

    miss = score_ranking(["b", "d", "a"], {"a"}, k=2)
    assert (miss["hit"], miss["recall"], miss["reciprocal_rank"], miss["ndcg"]) == (False, 0.0, 0.0, 0.0)
    assert miss["first_relevant_rank"] == 3  # found, just below the cut-off


def test_relevance_is_phrase_based_and_ignores_case_and_spacing():
    chunks = [
        {"document_id": "d1", "chunk_index": 0, "text": "Total revenue\nwas $5.2 million"},
        {"document_id": "d2", "chunk_index": 0, "text": "total REVENUE was $5.2  million too"},
        {"document_id": "d2", "chunk_index": 1, "text": "vacation days"},
    ]
    assert relevant_keys(chunks, "revenue was $5.2 million") == {"d1:0", "d2:0"}
    assert relevant_keys(chunks, "revenue was $5.2 million", "d2") == {"d2:0"}
    assert relevant_keys(chunks, "nothing like this") == set()


def test_evaluate_scores_each_mode_and_reports_unmatched_cases():
    chunks = [
        {"document_id": "d", "chunk_index": i, "document_name": "x.txt", "page_number": None,
         "text": text, "embedding": emb}
        for i, (text, emb) in enumerate([("apples are red", [1.0, 0.0]), ("bananas are yellow", [0.0, 1.0])])
    ]
    cases = [
        {"id": "1", "question": "bananas", "expected_text": "bananas are yellow"},
        {"id": "2", "question": "pears", "expected_text": "pears are green"},
    ]
    # The "embedding" of the question points at apples: semantic gets it wrong, keywords right.
    result = evaluate(cases, chunks, k=1, embed_fn=lambda qs: [[1.0, 0.0] for _ in qs], rerank_fn=None)
    assert (result["cases_scored"], result["cases_skipped"]) == (1, 1)
    assert result["summary"]["semantic"]["hit_rate"] == 0.0
    assert result["summary"]["keyword"]["hit_rate"] == 1.0
    skipped = next(c for c in result["cases"] if c["case_id"] == "2")
    assert skipped["relevant_passages"] == 0 and skipped["modes"] == {}


DOCS = {
    "revenue.txt": (
        "Quarterly Revenue Report\n\nTotal revenue for Q3 2026 was $5.2 million, an increase of 12% over Q2. "
        "The East region contributed the largest share, driven by strong demand for Widget A."
    ),
    "handbook.txt": (
        "Employee Handbook\n\nAll employees are entitled to 20 days of paid vacation per year. "
        "Remote work is permitted up to 3 days per week with manager approval."
    ),
    "security.txt": (
        "Security Policy\n\nPasswords must be rotated every 90 days. Laptops must use full-disk encryption "
        "and lock after 5 minutes of inactivity."
    ),
}


@pytest.fixture(autouse=True)
def _uploads_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))


async def _upload_docs(client, token, org):
    ids = {}
    for name, text in DOCS.items():
        r = await client.post(
            "/api/v1/rag/documents/upload", headers=auth(token), params={"organization_id": org},
            files={"file": (name, text.encode(), "text/plain")},
        )
        assert r.status_code == 201, r.text
        ids[name] = r.json()["id"]
    return ids


@pytest.mark.asyncio
async def test_evaluation_run_scores_real_retrieval(async_client):
    token, org = await register(async_client, "rag-eval1@example.com")
    ids = await _upload_docs(async_client, token, org)
    params = {"organization_id": org}

    url = "/api/v1/rag/evaluation/cases"
    for question, phrase in [
        ("How much money did we make in the third quarter?", "$5.2 million"),
        ("How many vacation days do staff get?", "20 days of paid vacation"),
        ("How often do passwords need changing?", "rotated every 90 days"),
    ]:
        r = await async_client.post(url, headers=auth(token), params=params, json={"question": question, "expected_text": phrase})
        assert r.status_code == 201, r.text
        assert r.json()["relevant_passages"] == 1

    # A phrase no passage contains is refused, so every saved case can be scored.
    bad = await async_client.post(url, headers=auth(token), params=params, json={"question": "Bonus?", "expected_text": "annual bonus"})
    assert bad.status_code == 422
    # Pinning a case to the wrong document is refused for the same reason.
    wrong_doc = await async_client.post(
        url, headers=auth(token), params=params,
        json={"question": "Revenue?", "expected_text": "$5.2 million", "document_id": ids["handbook.txt"]},
    )
    assert wrong_doc.status_code == 422

    run = await async_client.post("/api/v1/rag/evaluation/runs", headers=auth(token), params=params, json={"k": 1})
    assert run.status_code == 201, run.text
    body = run.json()
    assert (body["k"], body["cases_scored"], body["cases_skipped"], body["passages"]) == (1, 3, 0, 3)
    assert set(body["summary"]) == {"semantic", "keyword", "hybrid", "hybrid_rerank"}
    # Each question clearly belongs to one of three short documents: the live search pipeline gets all of them.
    assert body["summary"]["hybrid_rerank"] == {"hit_rate": 1.0, "recall": 1.0, "precision": 1.0, "mrr": 1.0, "ndcg": 1.0}
    case = body["cases"][0]
    assert case["retrieved"][0]["relevant"] is True
    assert case["retrieved"][0]["document_name"] == "revenue.txt"

    listed = (await async_client.get("/api/v1/rag/evaluation/runs", headers=auth(token), params=params)).json()
    assert len(listed) == 1 and "cases" not in listed[0]
    detail = (await async_client.get(f"/api/v1/rag/evaluation/runs/{body['id']}", headers=auth(token), params=params)).json()
    assert detail["modes"]["hybrid_rerank"].startswith("Hybrid + reranker")

    log = (await async_client.get(f"/api/v1/organizations/{org}/audit-logs", headers=auth(token), params={"action": "rag.evaluation_run"})).json()
    assert log["items"][0]["details"]["hit_rate"] == 1.0

    # Deleting a document leaves its case unmatched: reported, not scored.
    await async_client.delete(f"/api/v1/rag/documents/{ids['security.txt']}", headers=auth(token), params=params)
    cases = (await async_client.get(url, headers=auth(token), params=params)).json()
    assert sorted(c["relevant_passages"] for c in cases) == [0, 1, 1]
    again = (await async_client.post("/api/v1/rag/evaluation/runs", headers=auth(token), params=params, json={"k": 1})).json()
    assert (again["cases_scored"], again["cases_skipped"]) == (2, 1)


@pytest.mark.asyncio
async def test_evaluation_roles_and_organizations(async_client):
    token, org = await register(async_client, "rag-eval2@example.com")
    viewer = await add_member(async_client, token, org, "rag-eval2-viewer@example.com", "viewer")
    other_token, other_org = await register(async_client, "rag-eval2-other@example.com", "Other")
    await _upload_docs(async_client, token, org)
    params = {"organization_id": org}
    url = "/api/v1/rag/evaluation/cases"

    # Nothing to run yet.
    empty = await async_client.post("/api/v1/rag/evaluation/runs", headers=auth(token), params=params, json={})
    assert empty.status_code == 422

    case = (await async_client.post(url, headers=auth(token), params=params, json={"question": "Revenue?", "expected_text": "$5.2 million"})).json()
    assert (await async_client.get(url, headers=auth(viewer), params=params)).status_code == 200
    assert (await async_client.post(url, headers=auth(viewer), params=params, json={"question": "Revenue?", "expected_text": "$5.2 million"})).status_code == 403
    assert (await async_client.post("/api/v1/rag/evaluation/runs", headers=auth(viewer), params=params, json={})).status_code == 403
    assert (await async_client.delete(f"{url}/{case['id']}", headers=auth(viewer), params=params)).status_code == 403

    # Another organization can't see, delete or score against this one's cases.
    assert (await async_client.get(url, headers=auth(other_token), params={"organization_id": other_org})).json() == []
    assert (await async_client.delete(f"{url}/{case['id']}", headers=auth(other_token), params={"organization_id": other_org})).status_code == 404

    assert (await async_client.delete(f"{url}/{case['id']}", headers=auth(token), params=params)).status_code == 204
    assert (await async_client.get(url, headers=auth(token), params=params)).json() == []
