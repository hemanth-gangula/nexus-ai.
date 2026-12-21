import pytest

from app.alerts.scheduler import evaluate_active_rules
from tests.org_helpers import add_member, auth
from tests.test_alerts_api import _setup

RULE = {
    "name": "Revenue too high",
    "metric_type": "threshold",
    "metric_column": "revenue",
    "aggregation": "sum",
    "condition": "gt",
    "threshold_value": 1000,
    "severity": "critical",
}


async def _notifications(client, token, org):
    r = await client.get("/api/v1/notifications", headers=auth(token), params={"organization_id": org})
    assert r.status_code == 200, r.text
    return r.json()


async def _create_rule(client, token, org, dataset_id):
    r = await client.post(
        f"/api/v1/alerts/datasets/{dataset_id}/rules", headers=auth(token), params={"organization_id": org}, json=RULE
    )
    assert r.status_code == 201
    return r.json()["id"]


@pytest.mark.asyncio
async def test_triggered_alert_notifies_every_member(async_client, tmp_path, monkeypatch):
    owner, org, dataset_id = await _setup(async_client, "notify-owner@example.com", tmp_path, monkeypatch)
    viewer = await add_member(async_client, owner, org, "notify-viewer@example.com", "viewer")
    rule_id = await _create_rule(async_client, owner, org, dataset_id)

    r = await async_client.post(f"/api/v1/alerts/rules/{rule_id}/evaluate", headers=auth(owner), params={"organization_id": org})
    assert r.json()["triggered"] is True

    for token in (owner, viewer):
        body = await _notifications(async_client, token, org)
        alert = [n for n in body["items"] if n["kind"] == "alert.triggered"]
        assert len(alert) == 1
        assert alert[0]["title"] == "Alert: Revenue too high"
        assert alert[0]["link"] == f"/dashboard/datasets/{dataset_id}/alerts"
        assert body["unread"] >= 1


@pytest.mark.asyncio
async def test_joining_notifies_the_inviter_and_mark_read(async_client, tmp_path, monkeypatch):
    owner, org, _ = await _setup(async_client, "join-owner@example.com", tmp_path, monkeypatch)
    await add_member(async_client, owner, org, "joiner@example.com", "analyst")

    body = await _notifications(async_client, owner, org)
    [joined] = [n for n in body["items"] if n["kind"] == "member.joined"]
    assert "joiner@example.com" in joined["body"]
    assert body["unread"] == 1

    r = await async_client.post(
        "/api/v1/notifications/read", headers=auth(owner), params={"organization_id": org}, json={"ids": [joined["id"]]}
    )
    assert r.status_code == 204
    after = await _notifications(async_client, owner, org)
    assert after["unread"] == 0
    assert after["items"][0]["read_at"] is not None


@pytest.mark.asyncio
async def test_notifications_are_private_to_each_user(async_client, tmp_path, monkeypatch):
    owner, org, _ = await _setup(async_client, "priv-owner@example.com", tmp_path, monkeypatch)
    member = await add_member(async_client, owner, org, "priv-member@example.com", "viewer")
    # The owner's "member joined" notification is not the member's.
    assert (await _notifications(async_client, member, org))["items"] == []
    # Marking "all read" as the member leaves the owner's unread count alone.
    await async_client.post("/api/v1/notifications/read", headers=auth(member), params={"organization_id": org}, json={})
    assert (await _notifications(async_client, owner, org))["unread"] == 1


@pytest.mark.asyncio
async def test_scheduled_check_creates_one_event_until_it_is_acknowledged(async_client, db_session, tmp_path, monkeypatch):
    owner, org, dataset_id = await _setup(async_client, "sched-owner@example.com", tmp_path, monkeypatch)
    await _create_rule(async_client, owner, org, dataset_id)

    first = await evaluate_active_rules(db_session)
    assert first == {"checked": 1, "triggered": 1, "new_events": 1, "failed": 0}
    # Still breached, but the first alert is unacknowledged: no duplicate.
    second = await evaluate_active_rules(db_session)
    assert second["triggered"] == 1 and second["new_events"] == 0

    events = (await async_client.get("/api/v1/alerts/events", headers=auth(owner), params={"organization_id": org})).json()
    assert len(events) == 1
    r = await async_client.patch(
        f"/api/v1/alerts/events/{events[0]['id']}", headers=auth(owner), params={"organization_id": org},
        json={"status": "acknowledged"},
    )
    assert r.status_code == 200, r.text
    third = await evaluate_active_rules(db_session)
    assert third["new_events"] == 1


@pytest.mark.asyncio
async def test_scheduled_check_survives_a_broken_rule(async_client, db_session, tmp_path, monkeypatch):
    owner, org, dataset_id = await _setup(async_client, "sched-broken@example.com", tmp_path, monkeypatch)
    await _create_rule(async_client, owner, org, dataset_id)
    broken = dict(RULE, name="Broken", metric_column="no_such_column")
    r = await async_client.post(
        f"/api/v1/alerts/datasets/{dataset_id}/rules", headers=auth(owner), params={"organization_id": org}, json=broken
    )
    if r.status_code == 201:  # creation may already reject an unknown column
        summary = await evaluate_active_rules(db_session)
        assert summary["failed"] == 1 and summary["new_events"] == 1
    else:
        summary = await evaluate_active_rules(db_session)
        assert summary["failed"] == 0 and summary["new_events"] == 1
