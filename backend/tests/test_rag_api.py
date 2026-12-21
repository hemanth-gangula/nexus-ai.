import pytest

DOC_A = (
    "Quarterly Revenue Report\n\n"
    "Total revenue for Q3 2026 was $5.2 million, an increase of 12% over Q2. "
    "The East region contributed the largest share, driven by strong demand "
    "for Widget A. Customer churn remained stable at 3% for the quarter."
).encode()

DOC_B = (
    "Employee Handbook\n\n"
    "All employees are entitled to 20 days of paid vacation per year. "
    "Remote work is permitted up to 3 days per week with manager approval."
).encode()


async def _setup(async_client, email, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    register = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "correct-horse-battery-staple",
            "full_name": "RAG Tester",
            "organization_name": "Acme Corp",
        },
    )
    token = register.json()["access_token"]
    me = await async_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    org_id = me.json()["memberships"][0]["organization_id"]
    return token, org_id


@pytest.mark.asyncio
async def test_upload_txt_document_creates_chunks_with_embeddings(async_client, tmp_path, monkeypatch):
    token, org_id = await _setup(async_client, "rag1@example.com", tmp_path, monkeypatch)

    response = await async_client.post(
        "/api/v1/rag/documents/upload",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        files={"file": ("revenue.txt", DOC_A, "text/plain")},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "ready"
    assert body["chunk_count"] >= 1


@pytest.mark.asyncio
async def test_upload_unsupported_file_type_marks_document_failed_not_500(async_client, tmp_path, monkeypatch):
    token, org_id = await _setup(async_client, "rag2@example.com", tmp_path, monkeypatch)

    response = await async_client.post(
        "/api/v1/rag/documents/upload",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        files={"file": ("archive.zip", b"PK\x03\x04", "application/zip")},
    )
    assert response.status_code == 201
    assert response.json()["status"] == "failed"
    assert response.json()["error_message"]


@pytest.mark.asyncio
async def test_search_retrieves_the_semantically_relevant_document_with_citations(
    async_client, tmp_path, monkeypatch
):
    token, org_id = await _setup(async_client, "rag3@example.com", tmp_path, monkeypatch)

    await async_client.post(
        "/api/v1/rag/documents/upload",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        files={"file": ("revenue.txt", DOC_A, "text/plain")},
    )
    await async_client.post(
        "/api/v1/rag/documents/upload",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        files={"file": ("handbook.txt", DOC_B, "text/plain")},
    )

    response = await async_client.post(
        "/api/v1/rag/search",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"query": "How much revenue did the company make last quarter?", "top_k": 2},
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["results"]) >= 1
    assert "revenue.txt" in body["results"][0]["document_name"]
    assert body["citations"][0]["document_name"] == "revenue.txt"
    assert body["reranked"] is True


@pytest.mark.asyncio
async def test_search_with_no_documents_returns_empty_results_not_an_error(async_client, tmp_path, monkeypatch):
    token, org_id = await _setup(async_client, "rag4@example.com", tmp_path, monkeypatch)

    response = await async_client.post(
        "/api/v1/rag/search",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"query": "anything"},
    )
    assert response.status_code == 200
    assert response.json()["results"] == []


@pytest.mark.asyncio
async def test_list_and_delete_document(async_client, tmp_path, monkeypatch):
    token, org_id = await _setup(async_client, "rag5@example.com", tmp_path, monkeypatch)

    upload = await async_client.post(
        "/api/v1/rag/documents/upload",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        files={"file": ("revenue.txt", DOC_A, "text/plain")},
    )
    document_id = upload.json()["id"]

    listing = await async_client.get(
        "/api/v1/rag/documents",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
    )
    assert len(listing.json()) == 1

    delete_response = await async_client.delete(
        f"/api/v1/rag/documents/{document_id}",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
    )
    assert delete_response.status_code == 204

    listing_after = await async_client.get(
        "/api/v1/rag/documents",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
    )
    assert len(listing_after.json()) == 0


@pytest.mark.asyncio
async def test_rag_endpoints_require_membership(async_client, tmp_path, monkeypatch):
    token, _org_id = await _setup(async_client, "rag6@example.com", tmp_path, monkeypatch)
    other_org_id = "00000000-0000-0000-0000-000000000000"

    response = await async_client.get(
        "/api/v1/rag/documents",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": other_org_id},
    )
    assert response.status_code == 403


class _FakeChatClient:
    def __init__(self, reply: str):
        self.reply = reply
        self.user_prompts: list[str] = []

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        self.user_prompts.append(user_prompt)
        return self.reply


@pytest.mark.asyncio
async def test_ask_answers_from_retrieved_excerpts_with_citations_and_records_it(
    async_client, tmp_path, monkeypatch
):
    from app.api.v1.rag import _get_chat_client_dependency
    from app.main import app

    token, org_id = await _setup(async_client, "rag-ask1@example.com", tmp_path, monkeypatch)
    headers = {"Authorization": f"Bearer {token}"}
    for name, content in (("revenue.txt", DOC_A), ("handbook.txt", DOC_B)):
        await async_client.post(
            "/api/v1/rag/documents/upload", headers=headers, params={"organization_id": org_id},
            files={"file": (name, content, "text/plain")},
        )

    fake = _FakeChatClient("Q3 revenue was $5.2 million, up 12% over Q2 [1].")
    app.dependency_overrides[_get_chat_client_dependency] = lambda: fake
    try:
        response = await async_client.post(
            "/api/v1/rag/ask", headers=headers, params={"organization_id": org_id},
            json={"question": "What was total revenue in Q3?", "top_k": 2},
        )
    finally:
        del app.dependency_overrides[_get_chat_client_dependency]

    assert response.status_code == 200
    body = response.json()
    assert body["blocked"] is False and body["no_excerpts"] is False
    assert body["answer"].startswith("Q3 revenue")
    assert body["excerpts"][0]["document_name"] == "revenue.txt"  # excerpt [1] is the relevant one
    assert body["cited_excerpts"] == [1] and body["invalid_citations"] == []
    assert {c["name"]: c["passed"] for c in body["checks"]} == {
        "cites_sources": True, "citations_valid": True, "numbers_traceable": True,
    }
    # Document text reached the model only as delimited excerpts.
    assert '<excerpt number="1" source="revenue.txt, page 1">' in fake.user_prompts[0]

    detail = await async_client.get(
        f"/api/v1/ai-observability/interactions/{body['interaction_id']}", headers=headers,
        params={"organization_id": org_id},
    )
    assert detail.status_code == 200
    assert detail.json()["kind"] == "rag"
    assert detail.json()["outcome"] == "answered"


@pytest.mark.asyncio
async def test_ask_with_no_documents_does_not_call_the_model(async_client, tmp_path, monkeypatch):
    from app.api.v1.rag import _get_chat_client_dependency
    from app.main import app

    token, org_id = await _setup(async_client, "rag-ask2@example.com", tmp_path, monkeypatch)
    fake = _FakeChatClient("invented")
    app.dependency_overrides[_get_chat_client_dependency] = lambda: fake
    try:
        response = await async_client.post(
            "/api/v1/rag/ask", headers={"Authorization": f"Bearer {token}"}, params={"organization_id": org_id},
            json={"question": "What is our vacation policy?"},
        )
    finally:
        del app.dependency_overrides[_get_chat_client_dependency]

    assert response.status_code == 200
    body = response.json()
    assert body["no_excerpts"] is True and body["answer"] is None
    assert fake.user_prompts == []


@pytest.mark.asyncio
async def test_ask_reports_blocked_when_groq_not_configured(async_client, tmp_path, monkeypatch):
    from app.api.v1.rag import _get_chat_client_dependency
    from app.main import app

    token, org_id = await _setup(async_client, "rag-ask3@example.com", tmp_path, monkeypatch)
    app.dependency_overrides[_get_chat_client_dependency] = lambda: None
    try:
        response = await async_client.post(
            "/api/v1/rag/ask", headers={"Authorization": f"Bearer {token}"}, params={"organization_id": org_id},
            json={"question": "Anything?"},
        )
    finally:
        del app.dependency_overrides[_get_chat_client_dependency]
    assert response.status_code == 200
    assert response.json()["blocked"] is True
    assert response.json()["blocked_reason"] == "groq_not_configured"


@pytest.mark.asyncio
async def test_ask_cannot_read_another_organizations_documents(async_client, tmp_path, monkeypatch):
    from app.api.v1.rag import _get_chat_client_dependency
    from app.main import app

    token_a, org_a = await _setup(async_client, "rag-ask4a@example.com", tmp_path, monkeypatch)
    await async_client.post(
        "/api/v1/rag/documents/upload", headers={"Authorization": f"Bearer {token_a}"},
        params={"organization_id": org_a}, files={"file": ("revenue.txt", DOC_A, "text/plain")},
    )
    token_b, org_b = await _setup(async_client, "rag-ask4b@example.com", tmp_path, monkeypatch)

    fake = _FakeChatClient("x")
    app.dependency_overrides[_get_chat_client_dependency] = lambda: fake
    try:
        own = await async_client.post(
            "/api/v1/rag/ask", headers={"Authorization": f"Bearer {token_b}"}, params={"organization_id": org_b},
            json={"question": "What was revenue?"},
        )
        other = await async_client.post(
            "/api/v1/rag/ask", headers={"Authorization": f"Bearer {token_b}"}, params={"organization_id": org_a},
            json={"question": "What was revenue?"},
        )
    finally:
        del app.dependency_overrides[_get_chat_client_dependency]
    assert own.json()["no_excerpts"] is True  # org A's document is invisible to org B
    assert other.status_code == 403
    assert fake.user_prompts == []
