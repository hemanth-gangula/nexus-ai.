"""Scheduled AI evaluation runs."""

import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy import select

from app.ai_eval.golden_set import SUITE_NAME
from app.models.ai_eval_schedule import AIEvalSchedule
from app.models.ai_observability import AIEvalRun
from app.models.notification import Notification
from app.services.ai_eval_schedule_service import EvalScheduleService
from tests.eval_fakes import CORRECT_SQL, ScriptedClient
from tests.org_helpers import add_member, auth, register, user_id_of

URL = "/api/v1/ai-observability/eval-schedules"
DAILY = {"frequency": "daily", "hour": 2, "minute": 30, "timezone": "Asia/Kolkata"}


async def _schedule(client, token, org, body=DAILY, suite=SUITE_NAME):
    r = await client.put(f"{URL}/{suite}", headers=auth(token), params={"organization_id": org}, json=body)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.asyncio
async def test_save_change_and_delete_a_schedule(async_client):
    owner, org = await register(async_client, "evs1@example.com")
    params = {"organization_id": org}
    schedule = await _schedule(async_client, owner, org)
    assert schedule["description"] == "Every day at 02:30 (Asia/Kolkata)"
    assert schedule["is_active"] and schedule["last_status"] is None
    next_at = datetime.fromisoformat(schedule["next_run_at"])
    assert (next_at.hour, next_at.minute) == (21, 0)  # 02:30 in India is 21:00 UTC the day before

    # Saving again replaces it: still one schedule per suite.
    changed = await _schedule(async_client, owner, org, {"frequency": "weekly", "weekday": 6, "hour": 23, "timezone": "UTC"})
    assert changed["id"] == schedule["id"] and changed["description"] == "Every Sunday at 23:00 (UTC)"
    assert [s["suite"] for s in (await async_client.get(URL, headers=auth(owner), params=params)).json()] == [SUITE_NAME]

    paused = await _schedule(async_client, owner, org, {**DAILY, "is_active": False})
    assert paused["is_active"] is False

    assert (await async_client.put(f"{URL}/nope", headers=auth(owner), params=params, json=DAILY)).status_code == 422
    r = await async_client.put(f"{URL}/{SUITE_NAME}", headers=auth(owner), params=params, json={**DAILY, "timezone": "Mars/Base"})
    assert r.status_code == 422 and r.json()["detail"] == "Unknown time zone 'Mars/Base'"

    assert (await async_client.delete(f"{URL}/{SUITE_NAME}", headers=auth(owner), params=params)).status_code == 204
    assert (await async_client.get(URL, headers=auth(owner), params=params)).json() == []
    assert (await async_client.delete(f"{URL}/{SUITE_NAME}", headers=auth(owner), params=params)).status_code == 404

    log = (await async_client.get(f"/api/v1/organizations/{org}/audit-logs", headers=auth(owner))).json()["items"]
    assert {"ai_eval_schedule.saved", "ai_eval_schedule.deleted"} <= {e["action"] for e in log}


@pytest.mark.asyncio
async def test_only_admins_manage_schedules(async_client):
    owner, org = await register(async_client, "evs2@example.com")
    analyst = await add_member(async_client, owner, org, "evs2-analyst@example.com", "analyst")
    admin = await add_member(async_client, owner, org, "evs2-admin@example.com", "admin")
    params = {"organization_id": org}
    assert (await async_client.get(URL, headers=auth(analyst), params=params)).status_code == 403
    assert (await async_client.put(f"{URL}/{SUITE_NAME}", headers=auth(analyst), params=params, json=DAILY)).status_code == 403
    await _schedule(async_client, admin, org)
    other, other_org = await register(async_client, "evs2-other@example.com", "Other Corp")
    assert (await async_client.get(URL, headers=auth(other), params={"organization_id": other_org})).json() == []


@pytest.mark.asyncio
async def test_scheduled_runs_and_the_admin_notifications(async_client, db_session):
    owner, org = await register(async_client, "evs3@example.com")
    analyst = await add_member(async_client, owner, org, "evs3-analyst@example.com", "analyst")
    schedule = await _schedule(async_client, owner, org)
    due = datetime.fromisoformat(schedule["next_run_at"]) + timedelta(minutes=1)

    # First run: everything passes, nothing to tell anyone.
    perfect = EvalScheduleService(db_session, client_factory=ScriptedClient)
    assert (await perfect.run_due(due - timedelta(minutes=2)))["due"] == 0
    assert await perfect.run_due(due) == {"due": 1, "ok": 1, "worse": 0, "failed": 0}
    runs = (await db_session.execute(select(AIEvalRun).order_by(AIEvalRun.created_at))).scalars().all()
    assert len(runs) == 1 and runs[0].schedule_id == uuid.UUID(schedule["id"]) and runs[0].triggered_by_user_id is None
    assert runs[0].passed_count == 11
    assert (await db_session.execute(select(Notification).where(Notification.kind.like("ai_eval.%")))).scalars().all() == []

    stored = await db_session.get(AIEvalSchedule, uuid.UUID(schedule["id"]))
    await db_session.refresh(stored)
    assert stored.last_status == "ok" and stored.last_run_id == runs[0].id
    assert stored.next_run_at.replace(tzinfo=due.tzinfo) > due  # moved to tomorrow

    # Next day the model gets two questions wrong: admins hear about it, analysts don't.
    broken_sql = {**CORRECT_SQL, "total_revenue": "SELECT 1", "order_count": "SELECT 2"}
    worse = EvalScheduleService(db_session, client_factory=lambda: ScriptedClient(broken_sql))
    assert await worse.run_due(due + timedelta(days=1)) == {"due": 1, "ok": 0, "worse": 1, "failed": 0}
    notes = (await db_session.execute(select(Notification).where(Notification.kind.like("ai_eval.%")))).scalars().all()
    owner_id = await user_id_of(async_client, owner)
    assert [(str(n.user_id), n.kind, n.title) for n in notes] == [
        (owner_id, "ai_eval.worse", "AI answers got worse: Data questions passed 9/11 (was 11/11)")
    ]
    assert await user_id_of(async_client, analyst) != owner_id

    listed = (await async_client.get(URL, headers=auth(owner), params={"organization_id": org})).json()[0]
    assert listed["last_status"] == "worse"
    runs_out = (await async_client.get("/api/v1/ai-observability/eval-runs", headers=auth(owner), params={"organization_id": org})).json()
    assert [r["schedule_id"] for r in runs_out] == [schedule["id"], schedule["id"]]


@pytest.mark.asyncio
async def test_a_scheduled_run_without_ai_configured_fails_and_says_why(async_client, db_session):
    owner, org = await register(async_client, "evs4@example.com")
    schedule = await _schedule(async_client, owner, org)
    due = datetime.fromisoformat(schedule["next_run_at"]) + timedelta(minutes=1)
    service = EvalScheduleService(db_session, client_factory=lambda: None)
    assert await service.run_due(due) == {"due": 1, "ok": 0, "worse": 0, "failed": 1}
    listed = (await async_client.get(URL, headers=auth(owner), params={"organization_id": org})).json()[0]
    assert listed["last_status"] == "failed" and "no GROQ_API_KEY" in listed["last_error"]
    notes = (await db_session.execute(select(Notification).where(Notification.kind.like("ai_eval.%")))).scalars().all()
    assert [n.title for n in notes] == ["Scheduled evaluation failed: Data questions"]

    # Paused schedules don't run.
    await _schedule(async_client, owner, org, {**DAILY, "is_active": False})
    assert (await service.run_due(due + timedelta(days=30)))["due"] == 0
