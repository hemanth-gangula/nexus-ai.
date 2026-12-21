import pytest

from app.api.v1.agents import _get_chat_client_dependency
from app.main import app

SALES_CSV = (
    b"region,revenue,order_date\n"
    b"East,1000,2026-09-01\nWest,900,2026-09-01\n"
    b"East,1200,2026-10-01\nWest,800,2026-10-01\n"
)


class FakeChatClient:
    def __init__(self, responses: list[str]):
        self.responses = list(responses)

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        return self.responses.pop(0)


async def _setup_dataset(async_client, email, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    register = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "correct-horse-battery-staple",
            "full_name": "Agent Tester",
            "organization_name": "Acme Corp",
        },
    )
    token = register.json()["access_token"]
    me = await async_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    org_id = me.json()["memberships"][0]["organization_id"]

    upload = await async_client.post(
        "/api/v1/ingestion/upload",
        headers={"Authorization": f"Bearer {token}"},
        data={"organization_id": org_id},
        files={"file": ("sales.csv", SALES_CSV, "text/csv")},
    )
    dataset_id = upload.json()["dataset"]["id"]
    return token, org_id, dataset_id


@pytest.mark.asyncio
async def test_agents_ask_reports_blocked_when_groq_not_configured(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup_dataset(async_client, "agentapi1@example.com", tmp_path, monkeypatch)
    # Force the no-key state explicitly rather than relying on the ambient
    # environment, which now has a real GROQ_API_KEY in backend/.env.
    app.dependency_overrides[_get_chat_client_dependency] = lambda: None
    try:
        response = await async_client.post(
            "/api/v1/agents/ask",
            headers={"Authorization": f"Bearer {token}"},
            params={"organization_id": org_id},
            json={"question": "How is the business doing?", "dataset_id": dataset_id},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["blocked"] is True
        assert body["blocked_reason"] == "groq_not_configured"
    finally:
        del app.dependency_overrides[_get_chat_client_dependency]


@pytest.mark.asyncio
async def test_agents_ask_runs_full_pipeline_with_injected_fake_client(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup_dataset(async_client, "agentapi2@example.com", tmp_path, monkeypatch)

    fake = FakeChatClient(
        [
            '["business_analyst", "forecasting"]',
            "FACTS: revenue reviewed.\nPREDICTIONS: see forecast.\nASSUMPTIONS: none.\nRECOMMENDATIONS: none.",
        ]
    )
    app.dependency_overrides[_get_chat_client_dependency] = lambda: fake
    try:
        response = await async_client.post(
            "/api/v1/agents/ask",
            headers={"Authorization": f"Bearer {token}"},
            params={"organization_id": org_id},
            json={"question": "How is revenue trending and what's the forecast?", "dataset_id": dataset_id},
        )
    finally:
        del app.dependency_overrides[_get_chat_client_dependency]

    assert response.status_code == 200
    body = response.json()
    assert body["blocked"] is False
    assert body["plan"] == ["business_analyst", "forecasting"]
    agent_names = [e["agent"] for e in body["execution_log"]]
    assert agent_names == ["supervisor", "business_analyst", "forecasting", "reporting"]
    assert body["business_analyst_result"]["total"] == 3900
    assert "FACTS" in body["final_answer"]


@pytest.mark.asyncio
async def test_agents_ask_without_a_dataset_still_runs(async_client, tmp_path, monkeypatch):
    token, org_id, _dataset_id = await _setup_dataset(async_client, "agentapi3@example.com", tmp_path, monkeypatch)

    fake = FakeChatClient(
        ['["rag_research"]', "FACTS: no documents found.\nPREDICTIONS: none.\nASSUMPTIONS: none.\nRECOMMENDATIONS: none."]
    )
    app.dependency_overrides[_get_chat_client_dependency] = lambda: fake
    try:
        response = await async_client.post(
            "/api/v1/agents/ask",
            headers={"Authorization": f"Bearer {token}"},
            params={"organization_id": org_id},
            json={"question": "What does our policy document say about refunds?"},
        )
    finally:
        del app.dependency_overrides[_get_chat_client_dependency]

    assert response.status_code == 200
    assert response.json()["rag_research_result"]["results"] == []


@pytest.mark.asyncio
async def test_agents_ask_requires_membership(async_client, tmp_path, monkeypatch):
    token, _org_id, dataset_id = await _setup_dataset(async_client, "agentapi4@example.com", tmp_path, monkeypatch)
    other_org_id = "00000000-0000-0000-0000-000000000000"

    response = await async_client.post(
        "/api/v1/agents/ask",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": other_org_id},
        json={"question": "anything", "dataset_id": dataset_id},
    )
    assert response.status_code == 403
