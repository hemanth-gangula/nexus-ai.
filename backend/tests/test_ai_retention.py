"""AI data retention: settings, the purge, and what it keeps."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models.agent_chat import AgentConversation, AgentTurn
from app.models.ai_observability import AIInteraction, AILLMCall
from app.models.chat import ChatConversation, ChatMessage
from app.models.organization import Organization
from app.models.workflow import WorkflowDirection, WorkflowExecution, WorkflowStatus
from app.retention.purge import purge_all
from tests.org_helpers import add_member, auth, register, user_id_of


def _url(org):
    return f"/api/v1/organizations/{org}/ai-retention"


async def _seed(db, org_id: uuid.UUID, user_id: uuid.UUID, age_days: int, label: str):
    created = datetime.now(UTC) - timedelta(days=age_days)
    interaction = AIInteraction(
        organization_id=org_id, user_id=user_id, kind="rag", question=f"secret question {label}",
        outcome="answered", answer_preview=f"secret answer {label}", generated_sql="SELECT 1",
        total_latency_ms=1200, llm_call_count=1, total_tokens=321,
        checks=[{"name": "cites_sources", "passed": True, "detail": f"quoted {label}"}], checks_passed=True,
        grounding={"score": 0.9, "quote": label}, groundedness_score=0.9,
        feedback_rating=1, feedback_comment=f"comment {label}", created_at=created,
    )
    db.add(interaction)
    await db.flush()
    db.add(AILLMCall(
        organization_id=org_id, interaction_id=interaction.id, purpose="answer", model="m", status="ok",
        latency_ms=1000, total_tokens=321, response_preview=f"raw model output {label}", created_at=created,
    ))
    dataset_free_chat = ChatConversation(
        organization_id=org_id, dataset_id=uuid.uuid4(), user_id=user_id, title=f"chat {label}",
        created_at=created, updated_at=created,
    )
    db.add(dataset_free_chat)
    await db.flush()
    db.add(ChatMessage(conversation_id=dataset_free_chat.id, position=0, role="user", kind="text", content=label, created_at=created))
    agent_chat = AgentConversation(
        organization_id=org_id, user_id=user_id, title=f"agents {label}", created_at=created, updated_at=created,
    )
    db.add(agent_chat)
    await db.flush()
    db.add(AgentTurn(conversation_id=agent_chat.id, position=0, question=label, response={"final_answer": label}, created_at=created))
    db.add(WorkflowExecution(
        organization_id=org_id, workflow_name="weekly_report", direction=WorkflowDirection.OUTBOUND,
        status=WorkflowStatus.PENDING_APPROVAL, payload={"requested_by": "ai_agents", "question": f"q {label}", "dataset_id": "x"},
        created_at=created,
    ))
    await db.commit()
    return interaction.id


@pytest.mark.asyncio
async def test_purge_removes_old_ai_text_but_keeps_the_numbers(async_client, db_session):
    token, org = await register(async_client, "ret1@example.com")
    org_id, user_id = uuid.UUID(org), uuid.UUID(await user_id_of(async_client, token))
    old_id = await _seed(db_session, org_id, user_id, 40, "old")
    new_id = await _seed(db_session, org_id, user_id, 5, "new")

    r = await async_client.get(_url(org), headers=auth(token))
    assert r.json() == {"retention_days": None, "choices": [7, 30, 90, 180, 365], "last_run_at": None, "pending_interactions": 0}
    # Nothing is removed while no period is chosen.
    assert (await async_client.post(f"{_url(org)}/purge", headers=auth(token))).status_code == 422

    r = await async_client.put(_url(org), headers=auth(token), json={"retention_days": 30})
    assert r.status_code == 200 and r.json()["pending_interactions"] == 1

    r = await async_client.post(f"{_url(org)}/purge", headers=auth(token))
    assert r.status_code == 200, r.text
    assert r.json() == {"interactions": 1, "llm_calls": 1, "conversations": 1, "agent_conversations": 1, "workflow_runs": 1}

    old = await db_session.get(AIInteraction, old_id)
    await db_session.refresh(old)
    assert (old.question, old.answer_preview, old.generated_sql, old.feedback_comment, old.grounding) == ("", None, None, None, None)
    assert old.checks == [{"name": "cites_sources", "passed": True}]
    # The numbers that feed charts and quality stats are untouched.
    assert (old.outcome, old.total_latency_ms, old.total_tokens, old.checks_passed, old.groundedness_score, old.feedback_rating) == (
        "answered", 1200, 321, True, 0.9, 1,
    )
    assert old.content_purged_at is not None
    calls = (await db_session.execute(select(AILLMCall).where(AILLMCall.interaction_id == old_id))).scalars().all()
    assert [c.response_preview for c in calls] == [None]

    new = await db_session.get(AIInteraction, new_id)
    assert new.question == "secret question new" and new.content_purged_at is None
    titles = {c.title for c in (await db_session.execute(select(ChatConversation).where(ChatConversation.organization_id == org_id))).scalars()}
    assert titles == {"chat new"}
    assert len((await db_session.execute(select(ChatMessage))).scalars().all()) == 1
    agent_titles = {c.title for c in (await db_session.execute(select(AgentConversation))).scalars()}
    assert agent_titles == {"agents new"}
    assert [t.question for t in (await db_session.execute(select(AgentTurn))).scalars()] == ["new"]
    payloads = [w.payload for w in (await db_session.execute(select(WorkflowExecution).where(WorkflowExecution.organization_id == org_id))).scalars()]
    assert sorted("question" in p for p in payloads) == [False, True]

    # The history API says the text was removed.
    page = (await async_client.get("/api/v1/ai-observability/interactions", headers=auth(token), params={"organization_id": org})).json()
    items = page["items"] if isinstance(page, dict) else page
    purged = next(i for i in items if i["id"] == str(old_id))
    assert purged["question"] == "" and purged["content_purged_at"]

    # Running again finds nothing new; the audit log has both actions.
    again = (await async_client.post(f"{_url(org)}/purge", headers=auth(token))).json()
    assert again == {"interactions": 0, "llm_calls": 0, "conversations": 0, "agent_conversations": 0, "workflow_runs": 0}
    log = (await async_client.get(f"/api/v1/organizations/{org}/audit-logs", headers=auth(token))).json()["items"]
    actions = [e["action"] for e in log]
    assert "organization.ai_retention_changed" in actions and actions.count("ai.data_purged") == 2


@pytest.mark.asyncio
async def test_the_hourly_job_only_touches_organizations_with_a_policy(async_client, db_session):
    token_a, org_a = await register(async_client, "ret2a@example.com", "A")
    token_b, org_b = await register(async_client, "ret2b@example.com", "B")
    a_id = await _seed(db_session, uuid.UUID(org_a), uuid.UUID(await user_id_of(async_client, token_a)), 10, "a")
    b_id = await _seed(db_session, uuid.UUID(org_b), uuid.UUID(await user_id_of(async_client, token_b)), 400, "b")
    await async_client.put(_url(org_a), headers=auth(token_a), json={"retention_days": 7})

    results = await purge_all(db_session)
    assert set(results) == {uuid.UUID(org_a)}
    assert (await db_session.get(AIInteraction, a_id)).content_purged_at is not None
    # Organization B chose no period: even 400-day-old content stays.
    assert (await db_session.get(AIInteraction, b_id)).question == "secret question b"
    org_row = await db_session.get(Organization, uuid.UUID(org_a))
    assert org_row.ai_retention_last_run_at is not None


@pytest.mark.asyncio
async def test_only_admins_change_retention_and_values_are_limited(async_client):
    token, org = await register(async_client, "ret3@example.com")
    analyst = await add_member(async_client, token, org, "ret3-analyst@example.com", "analyst")
    assert (await async_client.get(_url(org), headers=auth(analyst))).status_code == 200
    assert (await async_client.put(_url(org), headers=auth(analyst), json={"retention_days": 30})).status_code == 403
    assert (await async_client.post(f"{_url(org)}/purge", headers=auth(analyst))).status_code == 403
    assert (await async_client.put(_url(org), headers=auth(token), json={"retention_days": 3})).status_code == 422
    r = await async_client.put(_url(org), headers=auth(token), json={"retention_days": None})
    assert r.status_code == 200 and r.json()["retention_days"] is None
