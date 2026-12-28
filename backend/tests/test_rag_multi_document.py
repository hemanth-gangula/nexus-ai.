"""Answers from several documents: each relevant document keeps a passage,
chosen documents are always represented, and the answer reports which
documents it drew on."""

import pytest

from app.rag.answering import answer_from_excerpts
from app.rag.context_assembly import RAG_SYSTEM_PROMPT
from app.rag.multi_document import documents_used, select_excerpts


def _chunk(doc: str, index: int, rerank: float | None = None, combined: float = 0.5) -> dict:
    c = {"document_id": doc, "document_name": f"{doc}.txt", "chunk_index": index, "text": f"{doc} passage {index}",
         "combined_score": combined}
    if rerank is not None:
        c["rerank_score"] = rerank
    return c


def _labels(chunks):
    return [f"{c['document_id']}{c['chunk_index']}" for c in chunks]


def test_a_relevant_second_document_gets_a_slot_instead_of_one_document_taking_all():
    ranked = [_chunk("report", i, rerank=9 - i) for i in range(6)] + [_chunk("budget", 0, rerank=2.5)]
    assert _labels(select_excerpts(ranked, 5)) == ["report0", "report1", "report2", "report3", "budget0"]


def test_an_unrelated_document_is_not_added():
    ranked = [_chunk("report", i, rerank=9 - i) for i in range(6)] + [_chunk("handbook", 0, rerank=-9.5)]
    assert _labels(select_excerpts(ranked, 5)) == ["report0", "report1", "report2", "report3", "report4"]


def test_chosen_documents_are_kept_even_when_they_score_low():
    ranked = [_chunk("report", i, rerank=9 - i) for i in range(6)] + [_chunk("handbook", 0, rerank=-9.5)]
    picked = select_excerpts(ranked, 5, {"report", "handbook"})
    assert _labels(picked) == ["report0", "report1", "report2", "report3", "handbook0"]


def test_with_more_relevant_documents_than_slots_the_strongest_win():
    ranked = [_chunk(f"d{i}", 0, rerank=8 - i) for i in range(7)]
    assert _labels(select_excerpts(ranked, 5)) == ["d00", "d10", "d20", "d30", "d40"]


def test_without_a_reranker_a_document_counts_if_it_ranks_near_the_top():
    ranked = [_chunk("report", i) for i in range(6)] + [_chunk("budget", 0)] + [_chunk("report", 6 + i) for i in range(4)]
    ranked.append(_chunk("handbook", 0))  # position 11: beyond twice the 5 slots
    assert _labels(select_excerpts(ranked, 5)) == ["report0", "report1", "report2", "report3", "budget0"]


def test_order_stays_best_first_and_nothing_repeats():
    ranked = [_chunk("a", 0, rerank=5), _chunk("b", 0, rerank=4), _chunk("a", 1, rerank=3), _chunk("b", 1, rerank=2)]
    assert _labels(select_excerpts(ranked, 3)) == ["a0", "b0", "a1"]
    assert select_excerpts(ranked, 0) == [] and select_excerpts([], 5) == []


def test_documents_used_groups_excerpts_and_citations_by_document():
    excerpts = [_chunk("report", 0), _chunk("budget", 0), _chunk("report", 1)]
    assert documents_used(excerpts, [1, 2]) == [
        {"document_id": "report", "document_name": "report.txt", "excerpts": [1, 3], "cited": [1]},
        {"document_id": "budget", "document_name": "budget.txt", "excerpts": [2], "cited": [2]},
    ]


class _Fake:
    def __init__(self, reply):
        self.reply = reply

    def complete(self, system_prompt, user_prompt):
        return self.reply


def test_answers_report_the_documents_and_the_prompt_asks_to_name_them():
    assert "say which document each point comes from" in RAG_SYSTEM_PROMPT
    assert "never pick one silently" in RAG_SYSTEM_PROMPT
    excerpts = [_chunk("report", 0), _chunk("budget", 0)]
    result = answer_from_excerpts(_Fake("The report says X [1]; the budget says Y [2]."), "Compare", excerpts)
    assert [(d["document_name"], d["cited"]) for d in result["documents"]] == [("report.txt", [1]), ("budget.txt", [2])]
    blocked = answer_from_excerpts(None, "Compare", excerpts)
    assert blocked["documents"][0]["cited"] == []


# ---------- Through the API, with real embeddings and the reranker ----------

REPORT = "\n\n".join(
    f"Section {i}. Revenue in the third quarter was 4.8 million euros. Revenue by region in section {i}: "
    f"the Nordics, Central Europe and the United Kingdom all grew their revenue this quarter. " * 3
    for i in range(1, 7)
).encode()
BUDGET = (
    "Budget 2026\n\nThe budget planned third-quarter revenue of 5.0 million euros. "
    "Planned costs for the quarter were 3.1 million euros."
).encode()
HANDBOOK = "Employee handbook\n\nAll employees get 24 days of paid annual leave per year.".encode()


async def _library(async_client, tmp_path, monkeypatch, email):
    from tests.org_helpers import auth, register

    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org = await register(async_client, email)
    ids = {}
    for name, content in (("q3-report.txt", REPORT), ("budget-2026.txt", BUDGET), ("handbook.txt", HANDBOOK)):
        r = await async_client.post(
            "/api/v1/rag/documents/upload", headers=auth(token), params={"organization_id": org},
            files={"file": (name, content, "text/plain")},
        )
        assert r.status_code == 201, r.text
        ids[name] = r.json()["id"]
    return auth(token), org, ids


async def _ask(async_client, headers, org, body):
    from app.api.v1.rag import _get_chat_client_dependency
    from app.main import app

    fake = _Fake("Revenue was 4.8 million euros [1] against a budget of 5.0 million euros [2].")
    app.dependency_overrides[_get_chat_client_dependency] = lambda: fake
    try:
        r = await async_client.post("/api/v1/rag/ask", headers=headers, params={"organization_id": org}, json=body)
    finally:
        del app.dependency_overrides[_get_chat_client_dependency]
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.asyncio
async def test_a_question_across_documents_gets_passages_from_each(async_client, tmp_path, monkeypatch):
    headers, org, _ = await _library(async_client, tmp_path, monkeypatch, "rag-multi1@example.com")
    question = "Which regions grew revenue in the third quarter, and was revenue above the budget?"

    # Plain search: the long report takes every slot.
    search = await async_client.post(
        "/api/v1/rag/search", headers=headers, params={"organization_id": org}, json={"query": question, "top_k": 3}
    )
    assert {r["document_name"] for r in search.json()["results"]} == {"q3-report.txt"}

    # Answering keeps the budget's passage, and leaves the unrelated handbook out.
    body = await _ask(async_client, headers, org, {"question": question, "top_k": 3})
    names = [e["document_name"] for e in body["excerpts"]]
    assert len(names) == 3 and "budget-2026.txt" in names and "handbook.txt" not in names
    assert {d["document_name"] for d in body["documents"]} == {"q3-report.txt", "budget-2026.txt"}
    assert sum(len(d["cited"]) for d in body["documents"]) == 2


@pytest.mark.asyncio
async def test_chosen_documents_are_each_represented_and_others_left_out(async_client, tmp_path, monkeypatch):
    headers, org, ids = await _library(async_client, tmp_path, monkeypatch, "rag-multi2@example.com")
    body = await _ask(async_client, headers, org, {
        "question": "What was third-quarter revenue?", "top_k": 3,
        "document_ids": [ids["q3-report.txt"], ids["handbook.txt"]],
    })
    assert {e["document_name"] for e in body["excerpts"]} == {"q3-report.txt", "handbook.txt"}

    only_report = await _ask(async_client, headers, org, {
        "question": "What was third-quarter revenue?", "top_k": 3, "document_ids": [ids["q3-report.txt"]],
    })
    assert {e["document_name"] for e in only_report["excerpts"]} == {"q3-report.txt"}

    too_many = await async_client.post(
        "/api/v1/rag/ask", headers=headers, params={"organization_id": org},
        json={"question": "x", "document_ids": [ids["handbook.txt"]] * 11},
    )
    assert too_many.status_code == 422
