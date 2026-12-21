import pytest

from app.api.v1.ai import _get_chat_client_dependency
from app.main import app

SALES_CSV = b"region,revenue\nEast,100\nWest,200\nEast,150\n"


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
            "full_name": "AI Tester",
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
async def test_ask_reports_blocked_when_groq_not_configured(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup_dataset(async_client, "ai1@example.com", tmp_path, monkeypatch)
    # Force the no-key state explicitly rather than relying on the ambient
    # environment, which now has a real GROQ_API_KEY in backend/.env.
    app.dependency_overrides[_get_chat_client_dependency] = lambda: None
    try:
        response = await async_client.post(
            f"/api/v1/ai/datasets/{dataset_id}/ask",
            headers={"Authorization": f"Bearer {token}"},
            params={"organization_id": org_id},
            json={"question": "What is total revenue?"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["blocked"] is True
        assert body["blocked_reason"] == "groq_not_configured"
    finally:
        del app.dependency_overrides[_get_chat_client_dependency]


@pytest.mark.asyncio
async def test_ask_with_injected_fake_client_executes_real_query(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup_dataset(async_client, "ai2@example.com", tmp_path, monkeypatch)

    fake = FakeChatClient(
        [
            "SELECT region, SUM(revenue) AS total FROM dataset GROUP BY region",
            "East has the highest total revenue at 250.",
        ]
    )
    app.dependency_overrides[_get_chat_client_dependency] = lambda: fake
    try:
        response = await async_client.post(
            f"/api/v1/ai/datasets/{dataset_id}/ask",
            headers={"Authorization": f"Bearer {token}"},
            params={"organization_id": org_id},
            json={"question": "Which region has the most revenue?"},
        )
    finally:
        del app.dependency_overrides[_get_chat_client_dependency]

    assert response.status_code == 200
    body = response.json()
    assert body["blocked"] is False
    assert body["sql_rejected"] is False
    assert body["row_count"] == 2
    assert "East" in body["explanation"]


@pytest.mark.asyncio
async def test_ask_rejects_unsafe_model_output_via_real_http_path(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup_dataset(async_client, "ai3@example.com", tmp_path, monkeypatch)

    fake = FakeChatClient(["DROP TABLE dataset"])
    app.dependency_overrides[_get_chat_client_dependency] = lambda: fake
    try:
        response = await async_client.post(
            f"/api/v1/ai/datasets/{dataset_id}/ask",
            headers={"Authorization": f"Bearer {token}"},
            params={"organization_id": org_id},
            json={"question": "Delete all my data"},
        )
    finally:
        del app.dependency_overrides[_get_chat_client_dependency]

    assert response.status_code == 200
    body = response.json()
    assert body["sql_rejected"] is True
    assert body["rows"] is None


@pytest.mark.asyncio
async def test_ask_requires_membership(async_client, tmp_path, monkeypatch):
    token, _org_id, dataset_id = await _setup_dataset(async_client, "ai4@example.com", tmp_path, monkeypatch)
    other_org_id = "00000000-0000-0000-0000-000000000000"

    response = await async_client.post(
        f"/api/v1/ai/datasets/{dataset_id}/ask",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": other_org_id},
        json={"question": "anything"},
    )
    assert response.status_code == 403
