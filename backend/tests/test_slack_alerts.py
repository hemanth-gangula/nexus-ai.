"""Slack alerts: an organization connects a webhook; rules with Slack on post there when they trigger."""

import pytest
import httpx

from app.alerts.slack import HttpSlackSender, SlackResult
from app.models.organization import Organization
from tests.org_helpers import add_member, auth, register

SALES_CSV = b"region,revenue\nEast,100\nWest,200\nEast,150\n"  # revenue sum = 450
WEBHOOK = "https://hooks.slack.com/services/T000/B000/abcdefghijklWXYZ"


@pytest.fixture(autouse=True)
def _uploads_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))


def _slack(org):
    return f"/api/v1/organizations/{org}/slack"


async def _dataset(client, token, org):
    r = await client.post(
        "/api/v1/ingestion/upload", headers=auth(token), data={"organization_id": org},
        files={"file": ("sales.csv", SALES_CSV, "text/csv")},
    )
    assert r.status_code == 201, r.text
    return r.json()["dataset"]["id"]


async def _rule(client, token, org, dataset_id, notify_slack=True, name="Revenue <above> target"):
    r = await client.post(
        f"/api/v1/alerts/datasets/{dataset_id}/rules", headers=auth(token), params={"organization_id": org},
        json={
            "name": name, "metric_type": "threshold", "metric_column": "revenue", "aggregation": "sum",
            "condition": "gt", "threshold_value": 400, "severity": "critical", "notify_slack": notify_slack,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


async def _evaluate(client, token, org, rule_id):
    r = await client.post(f"/api/v1/alerts/rules/{rule_id}/evaluate", headers=auth(token), params={"organization_id": org})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.asyncio
async def test_connecting_slack_stores_the_webhook_encrypted_and_never_returns_it(async_client, db_session):
    token, org = await register(async_client, "slack1@example.com")
    r = await async_client.get(_slack(org), headers=auth(token))
    assert r.json()["connected"] is False

    r = await async_client.put(_slack(org), headers=auth(token), json={"webhook_url": WEBHOOK, "channel_label": "#alerts"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["connected"] is True and body["channel_label"] == "alerts"
    assert body["webhook_hint"] == "hooks.slack.com/services/…WXYZ"
    assert WEBHOOK not in r.text and "abcdefghijkl" not in r.text

    row = await db_session.get(Organization, __import__("uuid").UUID(org))
    await db_session.refresh(row)
    assert row.slack_webhook_encrypted and "hooks.slack.com" not in row.slack_webhook_encrypted

    log = (await async_client.get(f"/api/v1/organizations/{org}/audit-logs", headers=auth(token))).json()["items"]
    entry = next(e for e in log if e["action"] == "integration.slack_connected")
    assert "abcdefghijkl" not in str(entry)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "url",
    [
        "http://hooks.slack.com/services/T/B/x",  # not https
        "https://evil.example.com/services/T/B/x",  # another host
        "https://hooks.slack.com.evil.example.com/services/T/B/x",
        "https://user:pw@hooks.slack.com/services/T/B/x",
        "https://hooks.slack.com/api/chat.postMessage",  # not a webhook path
        "http://127.0.0.1:8000/api/v1/health",
    ],
)
async def test_only_slack_webhook_urls_are_accepted(async_client, url):
    token, org = await register(async_client, "slack2@example.com")
    r = await async_client.put(_slack(org), headers=auth(token), json={"webhook_url": url})
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_a_triggered_rule_with_slack_on_posts_the_alert(async_client, slack_outbox):
    token, org = await register(async_client, "slack3@example.com")
    await async_client.put(_slack(org), headers=auth(token), json={"webhook_url": WEBHOOK})
    dataset_id = await _dataset(async_client, token, org)
    on = await _rule(async_client, token, org, dataset_id)
    off = await _rule(async_client, token, org, dataset_id, notify_slack=False, name="Quiet rule")
    assert on["notify_slack"] is True and off["notify_slack"] is False

    result = await _evaluate(async_client, token, org, on["id"])
    assert result["triggered"] is True
    assert len(slack_outbox.posts) == 1
    url, payload = slack_outbox.posts[0]
    assert url == WEBHOOK
    assert "Critical alert" in payload["text"]
    blocks = str(payload["blocks"])
    # Slack control characters in the rule name are escaped.
    assert "Revenue &lt;above&gt; target" in blocks and "sales" in blocks and "450.00" in blocks
    assert result["event"]["details"]["slack"]["sent"] is True

    await _evaluate(async_client, token, org, off["id"])
    assert len(slack_outbox.posts) == 1


@pytest.mark.asyncio
async def test_slack_failures_are_recorded_and_do_not_undo_the_alert(async_client, slack_outbox):
    token, org = await register(async_client, "slack4@example.com")
    dataset_id = await _dataset(async_client, token, org)
    rule = await _rule(async_client, token, org, dataset_id)

    # Slack on for the rule, but the organization never connected it.
    result = await _evaluate(async_client, token, org, rule["id"])
    assert result["event"]["details"]["slack"] == {
        "sent": False, "error": "Slack isn't connected for this organization.", "at": result["event"]["details"]["slack"]["at"],
    }
    assert slack_outbox.posts == []

    await async_client.put(_slack(org), headers=auth(token), json={"webhook_url": WEBHOOK})
    slack_outbox.reply = SlackResult(False, "The Slack channel is archived.")
    await async_client.patch(f"/api/v1/alerts/events/{result['event']['id']}", headers=auth(token),
                             params={"organization_id": org}, json={"status": "acknowledged"})
    result = await _evaluate(async_client, token, org, rule["id"])
    assert result["triggered"] is True and result["event"]["status"] == "triggered"
    assert result["event"]["details"]["slack"]["error"] == "The Slack channel is archived."


@pytest.mark.asyncio
async def test_test_message_disconnect_and_roles(async_client, slack_outbox):
    token, org = await register(async_client, "slack5@example.com")
    analyst = await add_member(async_client, token, org, "slack5-analyst@example.com", "analyst")
    viewer = await add_member(async_client, token, org, "slack5-viewer@example.com", "viewer")

    r = await async_client.post(f"{_slack(org)}/test", headers=auth(token))
    assert r.json() == {"ok": False, "error": "Connect Slack first."}
    await async_client.put(_slack(org), headers=auth(token), json={"webhook_url": WEBHOOK})
    r = await async_client.post(f"{_slack(org)}/test", headers=auth(token))
    assert r.json() == {"ok": True, "error": None}
    assert "is connected" in slack_outbox.posts[0][1]["text"]

    # Analysts can see that Slack is connected (to use it on rules) but not change it.
    r = await async_client.get(_slack(org), headers=auth(analyst))
    assert r.status_code == 200 and r.json()["connected"] is True
    assert (await async_client.get(_slack(org), headers=auth(viewer))).status_code == 403
    for method, path in (("put", _slack(org)), ("delete", _slack(org)), ("post", f"{_slack(org)}/test")):
        kwargs = {"json": {"webhook_url": WEBHOOK}} if method == "put" else {}
        r = await getattr(async_client, method)(path, headers=auth(analyst), **kwargs)
        assert r.status_code == 403, (method, path)

    assert (await async_client.delete(_slack(org), headers=auth(token))).status_code == 204
    assert (await async_client.get(_slack(org), headers=auth(token))).json()["connected"] is False


@pytest.mark.asyncio
async def test_scheduled_checks_post_to_slack_too(async_client, db_session, slack_outbox):
    from app.alerts import scheduler

    token, org = await register(async_client, "slack6@example.com")
    await async_client.put(_slack(org), headers=auth(token), json={"webhook_url": WEBHOOK})
    dataset_id = await _dataset(async_client, token, org)
    await _rule(async_client, token, org, dataset_id)
    await scheduler.evaluate_active_rules(db_session)
    assert len(slack_outbox.posts) == 1
    # Not repeated while the alert is unacknowledged.
    await scheduler.evaluate_active_rules(db_session)
    assert len(slack_outbox.posts) == 1


@pytest.mark.asyncio
async def test_the_http_sender_explains_slack_errors():
    def handler(request: httpx.Request):
        assert request.url.host == "hooks.slack.com"
        if request.url.path.endswith("/gone"):
            return httpx.Response(404, text="no_service")
        if request.url.path.endswith("/redirect"):
            return httpx.Response(302, headers={"location": "http://127.0.0.1/"})
        return httpx.Response(200, text="ok")

    transport = httpx.MockTransport(handler)
    original = httpx.AsyncClient

    class Client(original):
        def __init__(self, **kwargs):
            super().__init__(transport=transport, **kwargs)

    httpx.AsyncClient = Client
    try:
        sender = HttpSlackSender()
        assert (await sender.post("https://hooks.slack.com/services/T/B/ok", {"text": "hi"})).ok
        gone = await sender.post("https://hooks.slack.com/services/T/B/gone", {"text": "hi"})
        assert not gone.ok and "removed in Slack" in gone.error
        # Redirects are not followed.
        moved = await sender.post("https://hooks.slack.com/services/T/B/redirect", {"text": "hi"})
        assert not moved.ok
    finally:
        httpx.AsyncClient = original
