"""Dismissing pending automation requests."""

import pytest

from tests.org_helpers import add_member, auth, register, user_id_of


async def _request(client, token, org, note="from analyst"):
    r = await client.post(
        "/api/v1/automation/trigger", headers=auth(token), params={"organization_id": org},
        json={"workflow_name": "revenue_threshold_alert", "payload": {"note": note}, "approved": False},
    )
    assert r.status_code == 201 and r.json()["status"] == "pending_approval", r.text
    return r.json()["id"]


def _dismiss(client, token, org, exec_id, reason=None):
    body = {"reason": reason} if reason is not None else None
    return client.post(
        f"/api/v1/automation/executions/{exec_id}/dismiss", headers=auth(token), params={"organization_id": org}, json=body
    )


async def _notifications(client, token, org):
    r = await client.get("/api/v1/notifications", headers=auth(token), params={"organization_id": org})
    return r.json()["items"]


@pytest.mark.asyncio
async def test_an_admin_dismisses_a_request_with_a_reason_and_the_requester_is_told(async_client):
    owner, org = await register(async_client, "dismiss1@example.com")
    analyst = await add_member(async_client, owner, org, "dismiss1-analyst@example.com", "analyst")
    exec_id = await _request(async_client, analyst, org)

    r = await _dismiss(async_client, owner, org, exec_id, "  Already ran it by hand this week.  ")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "dismissed"
    assert body["dismiss_reason"] == "Already ran it by hand this week."
    assert body["decided_by_user_id"] == await user_id_of(async_client, owner)
    assert body["triggered_by_user_id"] == await user_id_of(async_client, analyst)
    assert body["decided_at"]

    # It stays in the history, closed; it can't be approved or dismissed again.
    history = (await async_client.get("/api/v1/automation/history", headers=auth(owner), params={"organization_id": org})).json()
    assert [(e["id"], e["status"]) for e in history] == [(exec_id, "dismissed")]
    approve = await async_client.post(f"/api/v1/automation/executions/{exec_id}/approve", headers=auth(owner), params={"organization_id": org})
    assert approve.status_code == 409
    assert (await _dismiss(async_client, owner, org, exec_id)).status_code == 409

    notes = await _notifications(async_client, analyst, org)
    dismissed = [n for n in notes if n["kind"] == "workflow.request_dismissed"]
    assert len(dismissed) == 1
    assert dismissed[0]["title"] == "Request dismissed: Revenue threshold alert"
    assert dismissed[0]["body"] == "Already ran it by hand this week."
    assert not [n for n in await _notifications(async_client, owner, org) if n["kind"] == "workflow.request_dismissed"]

    log = (await async_client.get(f"/api/v1/organizations/{org}/audit-logs", headers=auth(owner), params={"action": "workflow"})).json()["items"]
    entry = next(e for e in log if e["action"] == "workflow.request_dismissed")
    assert entry["details"]["withdrawn_by_requester"] is False
    assert entry["details"]["reason"] == "Already ran it by hand this week."


@pytest.mark.asyncio
async def test_requesters_can_withdraw_their_own_requests_but_not_others(async_client):
    owner, org = await register(async_client, "dismiss2@example.com")
    analyst = await add_member(async_client, owner, org, "dismiss2-a@example.com", "analyst")
    other_analyst = await add_member(async_client, owner, org, "dismiss2-b@example.com", "analyst")
    viewer = await add_member(async_client, owner, org, "dismiss2-v@example.com", "viewer")
    exec_id = await _request(async_client, analyst, org)

    r = await _dismiss(async_client, other_analyst, org, exec_id)
    assert r.status_code == 403 and r.json()["detail"] == "Only admins can dismiss other people's requests."
    assert (await _dismiss(async_client, viewer, org, exec_id)).status_code == 403

    r = await _dismiss(async_client, analyst, org, exec_id)  # no body, no reason
    assert r.status_code == 200 and r.json()["status"] == "dismissed" and r.json()["dismiss_reason"] is None
    # Withdrawing your own request doesn't notify you about it.
    assert not [n for n in await _notifications(async_client, analyst, org) if n["kind"] == "workflow.request_dismissed"]


@pytest.mark.asyncio
async def test_only_pending_outbound_requests_in_your_organization_can_be_dismissed(async_client):
    owner, org = await register(async_client, "dismiss3@example.com")
    other_owner, other_org = await register(async_client, "dismiss3-other@example.com", "Other Co")
    exec_id = await _request(async_client, owner, org)

    # Another organization can't see it.
    assert (await _dismiss(async_client, other_owner, other_org, exec_id)).status_code == 404
    assert (await _dismiss(async_client, other_owner, org, exec_id)).status_code == 403

    # A run that already happened (here: failed, n8n not configured) isn't pending.
    ran = await async_client.post(
        "/api/v1/automation/trigger", headers=auth(owner), params={"organization_id": org},
        json={"workflow_name": "revenue_threshold_alert", "payload": {}, "approved": True},
    )
    assert ran.json()["status"] in ("failed", "success")
    assert (await _dismiss(async_client, owner, org, ran.json()["id"])).status_code == 409

    # Reasons are limited in length.
    assert (await _dismiss(async_client, owner, org, exec_id, "x" * 501)).status_code == 422


@pytest.mark.asyncio
async def test_approving_records_who_approved(async_client):
    owner, org = await register(async_client, "dismiss4@example.com")
    exec_id = await _request(async_client, owner, org)
    r = await async_client.post(f"/api/v1/automation/executions/{exec_id}/approve", headers=auth(owner), params={"organization_id": org})
    assert r.status_code == 200
    assert r.json()["decided_by_user_id"] == await user_id_of(async_client, owner) and r.json()["decided_at"]
