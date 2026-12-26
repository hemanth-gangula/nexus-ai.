"""Scheduled reports: timing, permissions, the runner, pausing."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models.notification import Notification
from app.models.report import Report
from app.models.report_schedule import ReportSchedule
from app.reporting.schedule_time import InvalidScheduleError, next_run_after
from app.services.report_schedule_service import ReportScheduleService
from tests.org_helpers import add_member, auth, register, user_id_of

CSV = b"region,revenue,order_date\nEast,100,2026-07-01\nWest,200,2026-07-02\nEast,150,2026-08-01\n"


def _utc(*args):
    return datetime(*args, tzinfo=UTC)


def test_next_runs_daily_weekly_monthly():
    # 2026-12-26 is a Saturday.
    noon = _utc(2026, 12, 26, 12, 0)
    assert next_run_after(noon, frequency="daily", hour=9) == _utc(2026, 12, 27, 9, 0)
    assert next_run_after(noon, frequency="daily", hour=13) == _utc(2026, 12, 26, 13, 0)
    # Strictly after: exactly at the time means the next day.
    assert next_run_after(_utc(2026, 12, 26, 9, 0), frequency="daily", hour=9) == _utc(2026, 12, 27, 9, 0)
    assert next_run_after(noon, frequency="weekly", hour=9, weekday=0) == _utc(2026, 12, 28, 9, 0)
    assert next_run_after(noon, frequency="monthly", hour=6, day_of_month=1) == _utc(2027, 1, 1, 6, 0)
    assert next_run_after(noon, frequency="monthly", hour=6, day_of_month=28) == _utc(2026, 12, 28, 6, 0)


def test_times_are_local_to_the_schedules_time_zone():
    noon = _utc(2026, 12, 26, 12, 0)
    # Monday 09:00 in India is 03:30 UTC.
    assert next_run_after(noon, frequency="weekly", hour=9, weekday=0, timezone="Asia/Kolkata") == _utc(2026, 12, 28, 3, 30)
    # 09:00 in New York is 14:00 UTC in winter (still ahead at noon UTC) and 13:00 UTC in summer.
    assert next_run_after(noon, frequency="daily", hour=9, timezone="America/New_York") == _utc(2026, 12, 26, 14, 0)
    july = _utc(2027, 7, 1, 0, 0)
    assert next_run_after(july, frequency="daily", hour=9, timezone="America/New_York") == _utc(2027, 7, 1, 13, 0)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"frequency": "hourly", "hour": 9}, "Frequency must be one of"),
        ({"frequency": "weekly", "hour": 9}, "day of the week"),
        ({"frequency": "monthly", "hour": 9, "day_of_month": 31}, "from 1 to 28"),
        ({"frequency": "daily", "hour": 24}, "between 00:00 and 23:59"),
        ({"frequency": "daily", "hour": 9, "timezone": "Mars/Base"}, "Unknown time zone 'Mars/Base'"),
    ],
)
def test_invalid_schedules(kwargs, message):
    with pytest.raises(InvalidScheduleError, match=message):
        next_run_after(_utc(2026, 12, 26), **kwargs)


async def _setup(client, email, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org = await register(client, email)
    r = await client.post(
        "/api/v1/ingestion/upload", headers=auth(token), data={"organization_id": org},
        files={"file": ("sales.csv", CSV, "text/csv")},
    )
    return token, org, r.json()["dataset"]["id"]


def _body(dataset_id, **overrides):
    body = {
        "dataset_id": dataset_id, "format": "csv", "metric_column": "revenue", "groupby_column": "region",
        "frequency": "weekly", "weekday": 0, "hour": 9, "timezone": "Asia/Kolkata",
    }
    return {**body, **overrides}


@pytest.mark.asyncio
async def test_create_run_now_and_the_runner(async_client, db_session, tmp_path, monkeypatch):
    token, org, ds = await _setup(async_client, "sched1@example.com", tmp_path, monkeypatch)
    params = {"organization_id": org}
    r = await async_client.post("/api/v1/report-schedules", headers=auth(token), params=params, json=_body(ds))
    assert r.status_code == 201, r.text
    schedule = r.json()
    assert schedule["description"] == "Every Monday at 09:00 (Asia/Kolkata)"
    assert schedule["dataset_name"] == "sales.csv" and schedule["is_active"] and schedule["last_status"] is None
    first_next = datetime.fromisoformat(schedule["next_run_at"])
    assert first_next.weekday() == 0 and (first_next.hour, first_next.minute) == (3, 30)

    # Run now: a report with the schedule's settings, and a notification for its owner.
    r = await async_client.post(f"/api/v1/report-schedules/{schedule['id']}/run", headers=auth(token), params=params)
    assert r.status_code == 200, r.text
    ran = r.json()
    assert ran["last_status"] == "ok" and ran["last_report_id"]
    assert ran["next_run_at"] == schedule["next_run_at"]  # running now doesn't move the schedule
    report = await db_session.get(Report, uuid.UUID(ran["last_report_id"]))
    assert report.parameters["schedule_id"] == schedule["id"] and report.parameters["metric_column"] == "revenue"
    notes = (await db_session.execute(select(Notification).where(Notification.kind == "report.scheduled"))).scalars().all()
    assert [n.title for n in notes] == ["Your scheduled report for sales.csv is ready"]

    # The runner: nothing is due before the time, then it runs once and moves a week on.
    service = ReportScheduleService(db_session)
    assert (await service.run_due(first_next - timedelta(minutes=1)))["due"] == 0
    summary = await service.run_due(first_next + timedelta(minutes=1))
    assert summary == {"due": 1, "ok": 1, "failed": 0, "paused": 0}
    stored = await db_session.get(ReportSchedule, uuid.UUID(schedule["id"]))
    await db_session.refresh(stored)
    assert stored.next_run_at.replace(tzinfo=UTC) == first_next + timedelta(days=7)
    assert (await service.run_due(first_next + timedelta(minutes=2)))["due"] == 0
    reports = (await db_session.execute(select(Report).where(Report.dataset_id == uuid.UUID(ds)))).scalars().all()
    assert len(reports) == 2

    # A server that was down for weeks runs it once, not once per missed week.
    late = first_next + timedelta(days=30)
    assert (await service.run_due(late))["due"] == 1
    await db_session.refresh(stored)
    assert stored.next_run_at.replace(tzinfo=UTC) > late

    # Paused schedules don't run; resuming starts from now.
    r = await async_client.patch(f"/api/v1/report-schedules/{schedule['id']}", headers=auth(token), params=params, json={"is_active": False})
    assert r.json()["is_active"] is False
    assert (await service.run_due(late + timedelta(days=60)))["due"] == 0
    r = await async_client.patch(f"/api/v1/report-schedules/{schedule['id']}", headers=auth(token), params=params, json={"is_active": True})
    assert datetime.fromisoformat(r.json()["next_run_at"]) > datetime.now(UTC)

    log = (await async_client.get(f"/api/v1/organizations/{org}/audit-logs", headers=auth(token))).json()["items"]
    actions = [e["action"] for e in log]
    assert {"report_schedule.created", "report_schedule.run_now", "report_schedule.updated"} <= set(actions)


@pytest.mark.asyncio
async def test_validation_and_who_may_change_a_schedule(async_client, tmp_path, monkeypatch):
    owner, org, ds = await _setup(async_client, "sched2@example.com", tmp_path, monkeypatch)
    params = {"organization_id": org}
    url = "/api/v1/report-schedules"
    assert (await async_client.post(url, headers=auth(owner), params=params, json=_body(ds, metric_column="profit"))).json()["detail"] == "Column 'profit' does not exist in this dataset"
    assert (await async_client.post(url, headers=auth(owner), params=params, json=_body(ds, timezone="Mars/Base"))).status_code == 422
    assert (await async_client.post(url, headers=auth(owner), params=params, json=_body(ds, weekday=None))).json()["detail"] == "Choose the day of the week"

    viewer = await add_member(async_client, owner, org, "sched2-viewer@example.com", "viewer")
    analyst = await add_member(async_client, owner, org, "sched2-analyst@example.com", "analyst")
    assert (await async_client.post(url, headers=auth(viewer), params=params, json=_body(ds))).status_code == 403

    schedule = (await async_client.post(url, headers=auth(analyst), params=params, json=_body(ds, frequency="daily"))).json()
    assert schedule["description"] == "Every day at 09:00 (Asia/Kolkata)" and schedule["weekday"] is None
    # Everyone sees the organization's schedules.
    assert [s["id"] for s in (await async_client.get(url, headers=auth(viewer), params=params)).json()] == [schedule["id"]]
    assert (await async_client.get(url, headers=auth(viewer), params={**params, "dataset_id": str(uuid.uuid4())})).json() == []

    # Another analyst can't change it; an admin (here the owner) can.
    other = await add_member(async_client, owner, org, "sched2-other@example.com", "analyst")
    r = await async_client.delete(f"{url}/{schedule['id']}", headers=auth(other), params=params)
    assert r.status_code == 403
    assert (await async_client.delete(f"{url}/{schedule['id']}", headers=auth(owner), params=params)).status_code == 204
    assert (await async_client.get(url, headers=auth(owner), params=params)).json() == []

    # Another organization sees nothing and gets 404.
    stranger, other_org = await register(async_client, "sched2-stranger@example.com", "Other Corp")
    mine = (await async_client.post(url, headers=auth(owner), params=params, json=_body(ds))).json()
    assert (await async_client.post(f"{url}/{mine['id']}/run", headers=auth(stranger), params={"organization_id": other_org})).status_code == 404


@pytest.mark.asyncio
async def test_a_schedule_pauses_when_its_creator_loses_access(async_client, db_session, tmp_path, monkeypatch):
    owner, org, ds = await _setup(async_client, "sched3@example.com", tmp_path, monkeypatch)
    params = {"organization_id": org}
    analyst = await add_member(async_client, owner, org, "sched3-analyst@example.com", "analyst")
    schedule = (await async_client.post("/api/v1/report-schedules", headers=auth(analyst), params=params, json=_body(ds))).json()

    analyst_id = await user_id_of(async_client, analyst)
    r = await async_client.patch(f"/api/v1/organizations/{org}/members/{analyst_id}", headers=auth(owner), json={"role": "viewer"})
    assert r.status_code == 200, r.text

    due = datetime.fromisoformat(schedule["next_run_at"]) + timedelta(minutes=1)
    assert (await ReportScheduleService(db_session).run_due(due)) == {"due": 1, "ok": 0, "failed": 0, "paused": 1}
    listed = (await async_client.get("/api/v1/report-schedules", headers=auth(owner), params=params)).json()[0]
    assert listed["is_active"] is False and listed["last_status"] == "failed"
    assert "no longer an analyst" in listed["last_error"]
    reports = (await db_session.execute(select(Report))).scalars().all()
    assert reports == []
