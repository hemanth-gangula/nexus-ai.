import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.api.v1.ai import _get_chat_client_dependency as ai_client_dep
from app.main import app
from app.models.ai_observability import AIInteraction
from app.services.overview_service import OverviewService
from tests.org_helpers import add_member, auth, register, upload_csv


class SequenceClient:
    def __init__(self, responses):
        self.responses = list(responses)

    def complete(self, system_prompt, user_prompt):
        return self.responses.pop(0)


@pytest.fixture()
def uploads(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))


@pytest.fixture()
def answering_client():
    app.dependency_overrides[ai_client_dep] = lambda: SequenceClient(
        ["SELECT SUM(revenue) AS total FROM dataset", "Total revenue is 450."]
    )
    yield
    app.dependency_overrides.pop(ai_client_dep, None)


async def _activity(client, token, org, days=7):
    return await client.get(
        "/api/v1/overview/activity", headers=auth(token), params={"organization_id": org, "days": days}
    )


@pytest.mark.asyncio
async def test_empty_workspace_has_zero_metrics_and_one_bucket_per_day(async_client):
    owner, org = await register(async_client, "ov-empty@example.com")
    r = await _activity(async_client, owner, org)
    assert r.status_code == 200
    body = r.json()
    assert body["bucket"] == "day"
    assert len(body["series"]) == 7
    assert body["metrics"]["ai_requests"] == {"current": 0, "previous": 0}
    assert body["metrics"]["success_rate"] == {"current": None, "previous": None}
    assert body["by_kind"] == {"nl_sql": 0, "agents": 0, "rag": 0}
    assert body["recent"] == []


@pytest.mark.asyncio
async def test_activity_counts_requests_uploads_and_lists_recent_without_question_text(
    async_client, uploads, answering_client
):
    owner, org = await register(async_client, "ov-owner@example.com")
    dataset_id = (await upload_csv(async_client, owner, org)).json()["dataset"]["id"]
    r = await async_client.post(
        f"/api/v1/ai/datasets/{dataset_id}/ask", headers=auth(owner), params={"organization_id": org},
        json={"question": "What is total revenue?"},
    )
    assert r.status_code == 200

    body = (await _activity(async_client, owner, org, days=1)).json()
    assert body["bucket"] == "hour"
    assert len(body["series"]) == 24
    assert body["metrics"]["ai_requests"]["current"] == 1
    assert body["metrics"]["success_rate"]["current"] == 100.0
    assert body["metrics"]["uploads"]["current"] == 1
    assert body["by_kind"]["nl_sql"] == 1
    assert sum(b["nl_sql"] for b in body["series"]) == 1
    assert sum(b["uploads"] for b in body["series"]) == 1

    [recent] = body["recent"]
    assert recent["kind"] == "nl_sql" and recent["outcome"] == "answered"
    assert recent["dataset_name"] and recent["mine"] is True
    assert "question" not in recent and "answer_preview" not in recent

    # Any member can read the Overview; someone else's request isn't "mine".
    viewer = await add_member(async_client, owner, org, "ov-viewer@example.com", "viewer")
    seen = (await _activity(async_client, viewer, org, days=1)).json()
    assert seen["recent"][0]["mine"] is False


@pytest.mark.asyncio
async def test_activity_requires_membership_and_a_valid_range(async_client):
    owner, org = await register(async_client, "ov-a@example.com")
    outsider, _ = await register(async_client, "ov-b@example.com", org_name="Other Org")
    assert (await _activity(async_client, outsider, org)).status_code == 403
    assert (await _activity(async_client, owner, org, days=0)).status_code == 422
    assert (await _activity(async_client, owner, org, days=91)).status_code == 422


@pytest.mark.asyncio
async def test_previous_window_is_counted_separately(db_session):
    org = uuid.uuid4()
    now = datetime.now(UTC)

    def interaction(days_ago: float, outcome: str, tokens: int) -> AIInteraction:
        return AIInteraction(
            created_at=now - timedelta(days=days_ago), organization_id=org, kind="rag", question="q",
            outcome=outcome, total_latency_ms=10, llm_call_count=1, total_tokens=tokens, checks=[],
        )

    db_session.add_all([
        interaction(1, "answered", 100),
        interaction(2, "blocked", 0),
        interaction(10, "answered", 50),  # previous 7-day window
        interaction(20, "answered", 999),  # outside both windows
    ])
    await db_session.commit()

    body = await OverviewService(db_session).activity(org, 7)
    assert body["metrics"]["ai_requests"] == {"current": 2, "previous": 1}
    assert body["metrics"]["success_rate"] == {"current": 50.0, "previous": 100.0}
    assert body["metrics"]["tokens"] == {"current": 100, "previous": 50}
    assert body["by_kind"]["rag"] == 2
    assert sum(b["rag"] for b in body["series"]) == 2
