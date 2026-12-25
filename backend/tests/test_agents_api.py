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


async def _ask(async_client, token, org_id, dataset_id, question, responses):
    fake = FakeChatClient(responses)
    app.dependency_overrides[_get_chat_client_dependency] = lambda: fake
    try:
        return await async_client.post(
            "/api/v1/agents/ask",
            headers={"Authorization": f"Bearer {token}"},
            params={"organization_id": org_id},
            json={"question": question, "dataset_id": dataset_id},
        )
    finally:
        del app.dependency_overrides[_get_chat_client_dependency]


_AUTOMATION_REPLIES = [
    '["automation"]',
    '{"workflow": "weekly_report", "reason": "Asked for a PDF report."}',
    "FACTS: a report was requested and awaits approval.\nPREDICTIONS: none.\nASSUMPTIONS: none.\nRECOMMENDATIONS: none.",
]


@pytest.mark.asyncio
async def test_agents_request_a_workflow_that_waits_for_approval(async_client, tmp_path, monkeypatch):
    from tests.org_helpers import add_member

    token, org_id, dataset_id = await _setup_dataset(async_client, "agentapi-auto@example.com", tmp_path, monkeypatch)
    response = await _ask(async_client, token, org_id, dataset_id, "Make a PDF report of this dataset", _AUTOMATION_REPLIES)
    assert response.status_code == 200, response.text
    automation = response.json()["automation_result"]
    assert automation["status"] == "awaiting_approval"

    history = (await async_client.get(
        "/api/v1/automation/history", headers={"Authorization": f"Bearer {token}"}, params={"organization_id": org_id}
    )).json()
    assert len(history) == 1
    assert history[0]["id"] == automation["execution_id"]
    assert history[0]["status"] == "pending_approval"
    assert history[0]["workflow_name"] == "weekly_report"
    assert history[0]["payload"]["dataset_id"] == dataset_id

    log = (await async_client.get(
        f"/api/v1/organizations/{org_id}/audit-logs", headers={"Authorization": f"Bearer {token}"},
        params={"action": "workflow.trigger_requested"},
    )).json()
    assert log["items"][0]["details"]["requested_by"] == "ai_agents"

    # A viewer can ask the agents, but can't request workflows through them.
    viewer = await add_member(async_client, token, org_id, "agentapi-auto-viewer@example.com", "viewer")
    response = await _ask(async_client, viewer, org_id, dataset_id, "Make a PDF report of this dataset", _AUTOMATION_REPLIES)
    assert response.json()["automation_result"]["status"] == "not_allowed"
    history = (await async_client.get(
        "/api/v1/automation/history", headers={"Authorization": f"Bearer {token}"}, params={"organization_id": org_id}
    )).json()
    assert len(history) == 1
