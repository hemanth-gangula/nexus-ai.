"""Alert emails: members chosen on a rule are emailed when it triggers."""

import pytest

from app.api.v1.alerts import _get_email_sender_dependency
from app.main import app
from tests.org_helpers import add_member, auth, register, user_id_of

SALES_CSV = b"region,revenue\nEast,100\nWest,200\nEast,150\n"  # revenue sum = 450


class Outbox:
    def __init__(self, fail_for: str | None = None):
        self.messages = []
        self.fail_for = fail_for

    async def send(self, message):
        if self.fail_for and message.to == self.fail_for:
            return False
        self.messages.append(message)
        return True


@pytest.fixture()
def outbox():
    box = Outbox()
    app.dependency_overrides[_get_email_sender_dependency] = lambda: box
    yield box
    app.dependency_overrides.pop(_get_email_sender_dependency, None)


@pytest.fixture(autouse=True)
def _uploads_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))


async def _dataset(client, token, org):
    r = await client.post(
        "/api/v1/ingestion/upload",
        headers=auth(token),
        data={"organization_id": org},
        files={"file": ("sales.csv", SALES_CSV, "text/csv")},
    )
    assert r.status_code == 201, r.text
    return r.json()["dataset"]["id"]


async def _rule(client, token, org, dataset_id, recipients, threshold=400):
    return await client.post(
        f"/api/v1/alerts/datasets/{dataset_id}/rules",
        headers=auth(token),
        params={"organization_id": org},
        json={
            "name": "Revenue above target",
            "metric_type": "threshold",
            "metric_column": "revenue",
            "aggregation": "sum",
            "condition": "gt",
            "threshold_value": threshold,
            "severity": "critical",
            "email_recipient_ids": recipients,
        },
    )


async def _evaluate(client, token, org, rule_id):
    r = await client.post(f"/api/v1/alerts/rules/{rule_id}/evaluate", headers=auth(token), params={"organization_id": org})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.asyncio
async def test_chosen_members_are_emailed_when_a_rule_triggers(async_client, outbox):
    owner, org = await register(async_client, "alertmail1@example.com")
    analyst = await add_member(async_client, owner, org, "alertmail1-analyst@example.com", "analyst")
    await add_member(async_client, owner, org, "alertmail1-viewer@example.com", "viewer")
    dataset_id = await _dataset(async_client, owner, org)
    recipients = [await user_id_of(async_client, owner), await user_id_of(async_client, analyst)]

    rule = await _rule(async_client, owner, org, dataset_id, recipients)
    assert rule.status_code == 201, rule.text
    assert sorted(rule.json()["email_recipient_ids"]) == sorted(recipients)

    result = await _evaluate(async_client, owner, org, rule.json()["id"])
    assert result["triggered"] is True
    assert result["event"]["details"]["emails"] == {"sent": 2, "failed": 0}
    assert sorted(m.to for m in outbox.messages) == ["alertmail1-analyst@example.com", "alertmail1@example.com"]
    message = outbox.messages[0]
    assert message.subject == "[NEXUS AI] Critical alert: Revenue above target"
    assert "sales.csv" in message.text and "/dashboard/alerts" in message.text
    assert "450.00" in message.text


@pytest.mark.asyncio
async def test_no_email_when_the_rule_stays_within_bounds_or_has_no_recipients(async_client, outbox):
    owner, org = await register(async_client, "alertmail2@example.com")
    dataset_id = await _dataset(async_client, owner, org)
    me = await user_id_of(async_client, owner)

    quiet = (await _rule(async_client, owner, org, dataset_id, [me], threshold=10_000)).json()
    assert (await _evaluate(async_client, owner, org, quiet["id"]))["triggered"] is False

    silent = (await _rule(async_client, owner, org, dataset_id, [])).json()
    result = await _evaluate(async_client, owner, org, silent["id"])
    assert result["triggered"] is True
    assert "emails" not in result["event"]["details"]
    assert outbox.messages == []


@pytest.mark.asyncio
async def test_recipients_must_be_members_of_the_organization(async_client, outbox):
    owner, org = await register(async_client, "alertmail3@example.com")
    outsider, _ = await register(async_client, "alertmail3-outsider@example.com", "Other Org")
    dataset_id = await _dataset(async_client, owner, org)
    outsider_id = await user_id_of(async_client, outsider)

    bad = await _rule(async_client, owner, org, dataset_id, [outsider_id])
    assert bad.status_code == 400
    assert "members of this organization" in bad.json()["detail"]

    rule = (await _rule(async_client, owner, org, dataset_id, [])).json()
    patch = await async_client.patch(
        f"/api/v1/alerts/rules/{rule['id']}",
        headers=auth(owner),
        params={"organization_id": org},
        json={"email_recipient_ids": [outsider_id]},
    )
    assert patch.status_code == 400


@pytest.mark.asyncio
async def test_recipients_can_be_changed_and_people_who_left_are_skipped(async_client, outbox):
    owner, org = await register(async_client, "alertmail4@example.com")
    analyst = await add_member(async_client, owner, org, "alertmail4-analyst@example.com", "analyst")
    dataset_id = await _dataset(async_client, owner, org)
    owner_id, analyst_id = await user_id_of(async_client, owner), await user_id_of(async_client, analyst)

    rule = (await _rule(async_client, owner, org, dataset_id, [owner_id])).json()
    patched = await async_client.patch(
        f"/api/v1/alerts/rules/{rule['id']}",
        headers=auth(owner),
        params={"organization_id": org},
        json={"email_recipient_ids": [owner_id, analyst_id, analyst_id]},
    )
    assert patched.status_code == 200, patched.text
    assert sorted(patched.json()["email_recipient_ids"]) == sorted([owner_id, analyst_id])

    removed = await async_client.delete(f"/api/v1/organizations/{org}/members/{analyst_id}", headers=auth(owner))
    assert removed.status_code == 204
    result = await _evaluate(async_client, owner, org, rule["id"])
    assert result["event"]["details"]["emails"] == {"sent": 1, "failed": 0}
    assert [m.to for m in outbox.messages] == ["alertmail4@example.com"]


@pytest.mark.asyncio
async def test_a_failed_email_is_counted_and_does_not_undo_the_alert(async_client):
    box = Outbox(fail_for="alertmail5@example.com")
    app.dependency_overrides[_get_email_sender_dependency] = lambda: box
    try:
        owner, org = await register(async_client, "alertmail5@example.com")
        dataset_id = await _dataset(async_client, owner, org)
        rule = (await _rule(async_client, owner, org, dataset_id, [await user_id_of(async_client, owner)])).json()
        result = await _evaluate(async_client, owner, org, rule["id"])
        assert result["triggered"] is True
        assert result["event"]["details"]["emails"] == {"sent": 0, "failed": 1}
        events = await async_client.get("/api/v1/alerts/events", headers=auth(owner), params={"organization_id": org})
        assert len(events.json()) == 1
    finally:
        app.dependency_overrides.pop(_get_email_sender_dependency, None)


@pytest.mark.asyncio
async def test_scheduled_checks_email_too(async_client, db_session, monkeypatch):
    from app.alerts import scheduler

    box = Outbox()
    monkeypatch.setattr(scheduler, "get_email_sender", lambda: box)
    owner, org = await register(async_client, "alertmail6@example.com")
    dataset_id = await _dataset(async_client, owner, org)
    await _rule(async_client, owner, org, dataset_id, [await user_id_of(async_client, owner)])

    summary = await scheduler.evaluate_active_rules(db_session)
    assert summary["new_events"] == 1
    assert [m.to for m in box.messages] == ["alertmail6@example.com"]
    # Not repeated while the alert is still unacknowledged.
    await scheduler.evaluate_active_rules(db_session)
    assert len(box.messages) == 1
