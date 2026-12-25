"""Inbound webhook actions: n8n (with an API key) asks the app to do something."""

import json

import pytest

from app.api.v1.automation import _get_email_sender_dependency
from app.automation.webhook_security import sign_payload
from app.main import app
from tests.org_helpers import add_member, auth, register, upload_csv, user_id_of

KEYS = "/api/v1/organizations/{org}/api-keys"


class Outbox:
    def __init__(self):
        self.messages = []

    async def send(self, message):
        self.messages.append(message)
        return True


@pytest.fixture(autouse=True)
def _uploads_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))


@pytest.fixture()
def outbox():
    box = Outbox()
    app.dependency_overrides[_get_email_sender_dependency] = lambda: box
    yield box
    app.dependency_overrides.pop(_get_email_sender_dependency, None)


async def _org_with_key(client, email, role="analyst"):
    token, org = await register(client, email)
    key = await client.post(KEYS.format(org=org), headers=auth(token), json={"name": "n8n", "role": role})
    assert key.status_code == 201, key.text
    return token, org, key.json()["secret"]


async def _send(client, org, key, action, payload, workflow_name="n8n_test"):
    return await client.post(
        f"/api/v1/automation/webhooks/{org}",
        headers=auth(key),
        json={"workflow_name": workflow_name, "action": action, "payload": payload},
    )


async def _notifications(client, token, org):
    r = await client.get("/api/v1/notifications", headers=auth(token), params={"organization_id": org})
    return r.json()["items"]


@pytest.mark.asyncio
async def test_notify_sends_an_in_app_notification_to_members(async_client, outbox):
    token, org, key = await _org_with_key(async_client, "act1@example.com")
    viewer = await add_member(async_client, token, org, "act1-viewer@example.com", "viewer")

    r = await _send(async_client, org, key, "notify", {"title": "Revenue dropped 12%", "body": "Weekly check from n8n"})
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "success"
    assert r.json()["response"] == {"action": "notify", "result": {"notified": 2}}
    assert r.json()["payload"]["action"] == "notify"

    for who in (token, viewer):
        items = await _notifications(async_client, who, org)
        assert [(n["kind"], n["title"], n["link"]) for n in items if n["kind"] == "automation.notify"] == [
            ("automation.notify", "Revenue dropped 12%", "/dashboard/automation")
        ]

    # Only admins and owners.
    r = await _send(async_client, org, key, "notify", {"title": "For admins", "min_role": "admin", "link": "/dashboard/alerts"})
    assert r.json()["response"]["result"] == {"notified": 1}
    assert [n["title"] for n in await _notifications(async_client, viewer, org)] == ["Revenue dropped 12%"]


@pytest.mark.asyncio
async def test_notify_links_must_stay_inside_the_app(async_client):
    _token, org, key = await _org_with_key(async_client, "act2@example.com")
    for link in ("https://evil.example.com", "//evil.example.com", "/dashboard//evil.example.com", "javascript:alert(1)"):
        r = await _send(async_client, org, key, "notify", {"title": "Hi", "link": link})
        assert r.status_code == 422, link
        assert "inside the app" in r.json()["detail"]
    r = await _send(async_client, org, key, "notify", {"title": ""})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_check_alerts_evaluates_rules_and_emails_recipients(async_client, outbox):
    token, org, key = await _org_with_key(async_client, "act3@example.com")
    dataset_id = (await upload_csv(async_client, token, org)).json()["dataset"]["id"]
    me = await user_id_of(async_client, token)
    for name, threshold in (("Above 400", 400), ("Above 10k", 10_000)):
        created = await async_client.post(
            f"/api/v1/alerts/datasets/{dataset_id}/rules",
            headers=auth(token),
            params={"organization_id": org},
            json={
                "name": name, "metric_type": "threshold", "metric_column": "revenue", "aggregation": "sum",
                "condition": "gt", "threshold_value": threshold, "email_recipient_ids": [me],
            },
        )
        assert created.status_code == 201

    r = await _send(async_client, org, key, "check_alerts", {"dataset_id": dataset_id})
    assert r.status_code == 201, r.text
    result = r.json()["response"]["result"]
    assert (result["checked"], result["triggered"], result["new_alerts"], result["failed"]) == (2, 1, 1, 0)
    assert [m.to for m in outbox.messages] == ["act3@example.com"]

    # Still open, so a second check doesn't repeat the alert or the email.
    again = (await _send(async_client, org, key, "check_alerts", {})).json()["response"]["result"]
    assert (again["triggered"], again["new_alerts"]) == (1, 0)
    assert len(outbox.messages) == 1


@pytest.mark.asyncio
async def test_generate_report_creates_a_report_and_tells_members(async_client):
    token, org, key = await _org_with_key(async_client, "act4@example.com")
    dataset_id = (await upload_csv(async_client, token, org)).json()["dataset"]["id"]

    r = await _send(async_client, org, key, "generate_report", {"dataset_id": dataset_id, "format": "csv", "metric_column": "revenue"})
    assert r.status_code == 201, r.text
    result = r.json()["response"]["result"]
    assert result["format"] == "csv" and result["dataset"] == "sales.csv" and result["notified"] == 1

    reports = (await async_client.get("/api/v1/reports", headers=auth(token), params={"organization_id": org})).json()
    assert [x["id"] for x in reports] == [result["report_id"]]
    download = await async_client.get(
        f"/api/v1/reports/{result['report_id']}/download", headers=auth(token), params={"organization_id": org}
    )
    assert download.status_code == 200
    items = await _notifications(async_client, token, org)
    assert items[0]["kind"] == "report.ready" and items[0]["link"] == "/dashboard/reports"

    bad_column = await _send(async_client, org, key, "generate_report", {"dataset_id": dataset_id, "metric_column": "nope"})
    assert bad_column.status_code == 422
    assert "nope" in bad_column.json()["detail"]


@pytest.mark.asyncio
async def test_actions_only_reach_the_keys_own_organization(async_client):
    _token, org, key = await _org_with_key(async_client, "act5@example.com")
    other_token, other_org = await register(async_client, "act5-other@example.com", "Other Org")
    other_dataset = (await upload_csv(async_client, other_token, other_org)).json()["dataset"]["id"]

    # Another org's dataset, through this org's webhook: not found.
    for action in ("generate_report", "check_alerts"):
        r = await _send(async_client, org, key, action, {"dataset_id": other_dataset})
        assert r.status_code == 404, action
    # This key against the other org's webhook: refused outright.
    r = await _send(async_client, other_org, key, "notify", {"title": "Hi"})
    assert r.status_code == 403
    assert await _notifications(async_client, other_token, other_org) == []


@pytest.mark.asyncio
async def test_actions_need_an_api_key_and_a_known_name(async_client, monkeypatch):
    monkeypatch.setattr("app.api.v1.automation.settings.n8n_webhook_secret", "test-webhook-secret")
    token, org, key = await _org_with_key(async_client, "act6@example.com")

    # The shared signing secret only records; it can't run actions.
    raw = json.dumps({"workflow_name": "x", "action": "notify", "payload": {"title": "Hi"}}).encode()
    signed = await async_client.post(
        f"/api/v1/automation/webhooks/{org}",
        content=raw,
        headers={"X-Webhook-Signature": sign_payload("test-webhook-secret", raw), "Content-Type": "application/json"},
    )
    assert signed.status_code == 403
    assert "API key" in signed.json()["detail"]

    unknown = await _send(async_client, org, key, "delete_everything", {})
    assert unknown.status_code == 400
    assert "notify" in unknown.json()["detail"]

    # Failures are still in the history, with the reason.
    history = await async_client.get("/api/v1/automation/history", headers=auth(token), params={"organization_id": org})
    failed = [e for e in history.json() if e["status"] == "failed"]
    assert failed and "Unknown action" in failed[0]["error_message"]

    # The audit log names the key.
    await _send(async_client, org, key, "notify", {"title": "Audited"})
    log = await async_client.get(f"/api/v1/organizations/{org}/audit-logs", headers=auth(token), params={"action": "automation.action_run"})
    assert log.status_code == 200, log.text
    entry = log.json()["items"][0] if isinstance(log.json(), dict) else log.json()[0]
    assert entry["details"]["action"] == "notify"
    assert entry["details"]["via_api_key"] == key[:12]

    actions = await async_client.get("/api/v1/automation/actions", headers=auth(token), params={"organization_id": org})
    assert [a["name"] for a in actions.json()] == ["notify", "check_alerts", "generate_report"]


@pytest.mark.asyncio
async def test_without_an_action_the_request_is_only_recorded(async_client):
    token, org, key = await _org_with_key(async_client, "act7@example.com")
    r = await async_client.post(
        f"/api/v1/automation/webhooks/{org}", headers=auth(key), json={"workflow_name": "ping", "payload": {"a": 1}}
    )
    assert r.status_code == 201
    assert r.json()["response"] == {"acknowledged": True}
    assert await _notifications(async_client, token, org) == []
