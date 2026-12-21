"""Audit logging, password change, and rate limiting (Module 12)."""

import pytest

from app.security.rate_limit import ip_key, user_or_ip_key
from app.security.jwt import create_access_token
from tests.org_helpers import PASSWORD, add_member, auth, register, upload_csv, user_id_of


async def _audit(client, token, org, **params):
    r = await client.get(f"/api/v1/organizations/{org}/audit-logs", headers=auth(token), params=params)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.asyncio
async def test_audit_log_records_key_actions_with_actor_and_ip(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    owner, org = await register(async_client, "audit-owner@example.com", "Audited")
    await upload_csv(async_client, owner, org)
    viewer = await add_member(async_client, owner, org, "audit-viewer@example.com", "viewer")
    viewer_id = await user_id_of(async_client, viewer)
    await async_client.patch(
        f"/api/v1/organizations/{org}/members/{viewer_id}", headers=auth(owner), json={"role": "analyst"}
    )

    page = await _audit(async_client, owner, org)
    actions = [e["action"] for e in page["items"]]
    # Newest first.
    assert actions == [
        "member.role_changed",
        "member.joined",
        "invitation.created",
        "dataset.uploaded",
        "organization.created",
    ]
    role_change = page["items"][0]
    assert role_change["actor_email"] == "audit-owner@example.com"
    assert role_change["details"] == {"email": "audit-viewer@example.com", "old_role": "viewer", "new_role": "analyst"}
    assert role_change["ip_address"]  # captured from the request
    upload = page["items"][3]
    assert upload["details"]["rows"] == 3
    assert upload["resource_type"] == "dataset"


@pytest.mark.asyncio
async def test_audit_log_filters_by_action_prefix_and_paginates(async_client):
    owner, org = await register(async_client, "audit-filter@example.com")
    for i in range(3):
        await add_member(async_client, owner, org, f"audit-f{i}@example.com", "viewer")

    members_only = await _audit(async_client, owner, org, action="member")
    assert members_only["total"] == 3
    assert {e["action"] for e in members_only["items"]} == {"member.joined"}

    # "_" in a prefix must not act as a LIKE wildcard.
    assert (await _audit(async_client, owner, org, action="member_"))["total"] == 0

    page = await _audit(async_client, owner, org, limit=2, offset=0)
    assert page["total"] == 7  # org.created + 3 x (invitation.created, member.joined)
    assert len(page["items"]) == 2


@pytest.mark.asyncio
async def test_audit_log_requires_admin(async_client):
    owner, org = await register(async_client, "audit-perm@example.com")
    analyst = await add_member(async_client, owner, org, "audit-perm-analyst@example.com", "analyst")
    r = await async_client.get(f"/api/v1/organizations/{org}/audit-logs", headers=auth(analyst))
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_logins_are_audited_including_failures(async_client):
    owner, org = await register(async_client, "audit-login@example.com")
    bad = await async_client.post("/api/v1/auth/login", json={"email": "audit-login@example.com", "password": "nope-nope"})
    assert bad.status_code == 401
    good = await async_client.post("/api/v1/auth/login", json={"email": "audit-login@example.com", "password": PASSWORD})
    assert good.status_code == 200
    # Unknown email: still a clean 401, nothing to attribute it to.
    unknown = await async_client.post("/api/v1/auth/login", json={"email": "ghost@example.com", "password": "x"})
    assert unknown.status_code == 401

    page = await _audit(async_client, owner, org, action="auth")
    assert [e["action"] for e in page["items"]] == ["auth.login_succeeded", "auth.login_failed"]
    assert page["items"][1]["details"] == {"reason": "wrong_password"}


@pytest.mark.asyncio
async def test_change_password(async_client):
    owner, org = await register(async_client, "pw@example.com")
    wrong = await async_client.post(
        "/api/v1/auth/change-password",
        headers=auth(owner),
        json={"current_password": "not-it-at-all", "new_password": "a-brand-new-password"},
    )
    assert wrong.status_code == 400
    ok = await async_client.post(
        "/api/v1/auth/change-password",
        headers=auth(owner),
        json={"current_password": PASSWORD, "new_password": "a-brand-new-password"},
    )
    assert ok.status_code == 200
    # The old token is signed out; the fresh one returned keeps this session going.
    assert (await async_client.get("/api/v1/auth/me", headers=auth(owner))).status_code == 401
    owner = ok.json()["access_token"]
    old = await async_client.post("/api/v1/auth/login", json={"email": "pw@example.com", "password": PASSWORD})
    assert old.status_code == 401
    new = await async_client.post(
        "/api/v1/auth/login", json={"email": "pw@example.com", "password": "a-brand-new-password"}
    )
    assert new.status_code == 200
    actions = [e["action"] for e in (await _audit(async_client, owner, org, action="auth"))["items"]]
    assert "auth.password_changed" in actions


@pytest.mark.asyncio
async def test_login_is_rate_limited_per_ip(async_client, rate_limits_on):
    await register(async_client, "rl@example.com")
    statuses = []
    for _ in range(12):
        r = await async_client.post("/api/v1/auth/login", json={"email": "rl@example.com", "password": "wrong-password"})
        statuses.append(r.status_code)
    # 10/min per IP, counted per route (registering doesn't spend login's budget).
    assert statuses[:10] == [401] * 10
    assert statuses[10:] == [429, 429]
    assert r.headers["retry-after"] == "60"
    assert "Too many requests" in r.json()["detail"]


@pytest.mark.asyncio
async def test_health_is_never_rate_limited(async_client, rate_limits_on):
    for _ in range(150):  # above the 120/min default
        r = await async_client.get("/api/v1/health")
    assert r.status_code == 200


def test_rate_limit_key_is_per_user_when_signed_in():
    from starlette.requests import Request

    def make(headers):
        return Request({"type": "http", "headers": headers, "client": ("10.0.0.1", 1), "method": "GET", "path": "/"})

    token = create_access_token(__import__("uuid").UUID("00000000-0000-0000-0000-000000000001"))
    assert user_or_ip_key(make([(b"authorization", f"Bearer {token}".encode())])) == (
        "user:00000000-0000-0000-0000-000000000001"
    )
    assert user_or_ip_key(make([(b"authorization", b"Bearer garbage")])) == "ip:10.0.0.1"
    assert user_or_ip_key(make([])) == "ip:10.0.0.1"
    assert ip_key(make([])) == "ip:10.0.0.1"
