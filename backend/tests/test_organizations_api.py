import hashlib
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.models.invitation import OrganizationInvitation
from tests.org_helpers import (
    PASSWORD,
    add_member,
    auth,
    invite,
    register,
    register_via_invite,
    upload_csv,
    user_id_of,
)


async def _members(client, token, org):
    r = await client.get(f"/api/v1/organizations/{org}/members", headers=auth(token))
    assert r.status_code == 200, r.text
    return {m["email"]: m for m in r.json()}


@pytest.mark.asyncio
async def test_get_organization_reports_my_role_and_member_count(async_client):
    owner, org = await register(async_client, "org-get@example.com", "Globex")
    r = await async_client.get(f"/api/v1/organizations/{org}", headers=auth(owner))
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "Globex"
    assert body["my_role"] == "owner"
    assert body["member_count"] == 1


@pytest.mark.asyncio
async def test_full_invitation_flow_joins_without_creating_a_personal_org(async_client):
    owner, org = await register(async_client, "inv-owner@example.com", "Initech")
    created = await invite(async_client, owner, org, "New.Person@Example.com", "analyst")
    assert created.status_code == 201
    token = created.json()["token"]
    assert created.json()["email"] == "new.person@example.com"  # normalized
    assert created.json()["status"] == "pending"

    preview = await async_client.get(f"/api/v1/invitations/{token}")  # no auth needed
    assert preview.status_code == 200
    assert preview.json()["organization_name"] == "Initech"
    assert preview.json()["role"] == "analyst"

    joined = await register_via_invite(async_client, token, "new.person@example.com")
    assert joined.status_code == 201
    me = await async_client.get("/api/v1/auth/me", headers=auth(joined.json()["access_token"]))
    memberships = me.json()["memberships"]
    assert len(memberships) == 1
    assert memberships[0]["organization_id"] == org
    assert memberships[0]["role"] == "analyst"

    members = await _members(async_client, owner, org)
    assert members["new.person@example.com"]["role"] == "analyst"

    invitations = await async_client.get(f"/api/v1/organizations/{org}/invitations", headers=auth(owner))
    assert invitations.json()[0]["status"] == "accepted"
    assert "token" not in invitations.json()[0]  # never shown again


@pytest.mark.asyncio
async def test_invite_token_is_only_stored_hashed(async_client, db_session):
    owner, org = await register(async_client, "inv-hash@example.com")
    token = (await invite(async_client, owner, org, "hashed@example.com", "viewer")).json()["token"]
    row = (await db_session.execute(select(OrganizationInvitation))).scalars().one()
    assert row.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert token not in row.token_hash


@pytest.mark.asyncio
async def test_invitation_cannot_be_used_by_a_different_email(async_client):
    owner, org = await register(async_client, "inv-mismatch@example.com")
    token = (await invite(async_client, owner, org, "intended@example.com", "viewer")).json()["token"]
    r = await register_via_invite(async_client, token, "someone-else@example.com")
    assert r.status_code == 403
    # ...and nothing half-created: the intended person can still use it.
    assert (await register_via_invite(async_client, token, "intended@example.com")).status_code == 201


@pytest.mark.asyncio
async def test_invitation_is_single_use(async_client):
    owner, org = await register(async_client, "inv-once@example.com")
    token = (await invite(async_client, owner, org, "once@example.com", "viewer")).json()["token"]
    assert (await register_via_invite(async_client, token, "once@example.com")).status_code == 201
    other_owner, _ = await register(async_client, "inv-once-2@example.com")
    r = await async_client.post("/api/v1/invitations/accept", headers=auth(other_owner), json={"token": token})
    assert r.status_code in (403, 410)


@pytest.mark.asyncio
async def test_revoked_and_expired_invitations_are_rejected(async_client, db_session):
    owner, org = await register(async_client, "inv-revoke@example.com")
    revoked = (await invite(async_client, owner, org, "revoked@example.com", "viewer")).json()
    r = await async_client.delete(f"/api/v1/organizations/{org}/invitations/{revoked['id']}", headers=auth(owner))
    assert r.status_code == 204
    assert (await register_via_invite(async_client, revoked["token"], "revoked@example.com")).status_code == 410

    expired = (await invite(async_client, owner, org, "expired@example.com", "viewer")).json()
    row = await db_session.get(OrganizationInvitation, __import__("uuid").UUID(expired["id"]))
    row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await db_session.commit()
    r = await register_via_invite(async_client, expired["token"], "expired@example.com")
    assert r.status_code == 410
    assert "expired" in r.json()["detail"]


@pytest.mark.asyncio
async def test_reinviting_replaces_the_pending_link(async_client):
    owner, org = await register(async_client, "inv-again@example.com")
    first = (await invite(async_client, owner, org, "again@example.com", "viewer")).json()["token"]
    second = (await invite(async_client, owner, org, "again@example.com", "analyst")).json()["token"]
    assert (await register_via_invite(async_client, first, "again@example.com")).status_code == 410
    joined = await register_via_invite(async_client, second, "again@example.com")
    assert joined.status_code == 201


@pytest.mark.asyncio
async def test_inviting_an_existing_member_conflicts(async_client):
    owner, org = await register(async_client, "inv-dupe@example.com")
    r = await invite(async_client, owner, org, "INV-DUPE@example.com", "viewer")
    assert r.status_code == 409


@pytest.mark.asyncio
async def test_existing_user_accepts_invitation_into_a_second_org(async_client):
    owner, org = await register(async_client, "inv-second-owner@example.com", "Second Org")
    existing, own_org = await register(async_client, "inv-existing@example.com", "Own Org")
    token = (await invite(async_client, owner, org, "inv-existing@example.com", "viewer")).json()["token"]
    r = await async_client.post("/api/v1/invitations/accept", headers=auth(existing), json={"token": token})
    assert r.status_code == 201
    me = await async_client.get("/api/v1/auth/me", headers=auth(existing))
    assert {m["organization_id"] for m in me.json()["memberships"]} == {org, own_org}


@pytest.mark.asyncio
async def test_admin_cannot_escalate_to_owner_or_touch_owners(async_client):
    owner, org = await register(async_client, "esc-owner@example.com")
    admin = await add_member(async_client, owner, org, "esc-admin@example.com", "admin")
    viewer = await add_member(async_client, owner, org, "esc-viewer@example.com", "viewer")
    owner_id = await user_id_of(async_client, owner)
    viewer_id = await user_id_of(async_client, viewer)
    admin_id = await user_id_of(async_client, admin)

    assert (await invite(async_client, admin, org, "x@example.com", "owner")).status_code == 403
    r = await async_client.patch(
        f"/api/v1/organizations/{org}/members/{viewer_id}", headers=auth(admin), json={"role": "owner"}
    )
    assert r.status_code == 403
    r = await async_client.patch(
        f"/api/v1/organizations/{org}/members/{admin_id}", headers=auth(admin), json={"role": "owner"}
    )
    assert r.status_code == 403
    r = await async_client.patch(
        f"/api/v1/organizations/{org}/members/{owner_id}", headers=auth(admin), json={"role": "viewer"}
    )
    assert r.status_code == 403
    r = await async_client.delete(f"/api/v1/organizations/{org}/members/{owner_id}", headers=auth(admin))
    assert r.status_code == 403

    # ...but can manage non-owners.
    r = await async_client.patch(
        f"/api/v1/organizations/{org}/members/{viewer_id}", headers=auth(admin), json={"role": "analyst"}
    )
    assert r.status_code == 200
    assert r.json()["role"] == "analyst"


@pytest.mark.asyncio
async def test_lower_roles_cannot_manage_people(async_client):
    owner, org = await register(async_client, "low-owner@example.com")
    analyst = await add_member(async_client, owner, org, "low-analyst@example.com", "analyst")
    owner_id = await user_id_of(async_client, owner)
    assert (await invite(async_client, analyst, org, "y@example.com", "viewer")).status_code == 403
    assert (
        await async_client.get(f"/api/v1/organizations/{org}/invitations", headers=auth(analyst))
    ).status_code == 403
    r = await async_client.delete(f"/api/v1/organizations/{org}/members/{owner_id}", headers=auth(analyst))
    assert r.status_code == 403
    # Everyone can see who is in the org.
    assert (await async_client.get(f"/api/v1/organizations/{org}/members", headers=auth(analyst))).status_code == 200


@pytest.mark.asyncio
async def test_org_always_keeps_an_owner(async_client):
    owner, org = await register(async_client, "last-owner@example.com")
    owner_id = await user_id_of(async_client, owner)

    demote = await async_client.patch(
        f"/api/v1/organizations/{org}/members/{owner_id}", headers=auth(owner), json={"role": "admin"}
    )
    assert demote.status_code == 409
    leave = await async_client.delete(f"/api/v1/organizations/{org}/members/{owner_id}", headers=auth(owner))
    assert leave.status_code == 409

    second = await add_member(async_client, owner, org, "second-owner@example.com", "owner")
    assert second
    leave = await async_client.delete(f"/api/v1/organizations/{org}/members/{owner_id}", headers=auth(owner))
    assert leave.status_code == 204


@pytest.mark.asyncio
async def test_removed_member_loses_access_immediately(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    owner, org = await register(async_client, "rm-owner@example.com")
    analyst = await add_member(async_client, owner, org, "rm-analyst@example.com", "analyst")
    assert (await upload_csv(async_client, analyst, org)).status_code == 201

    analyst_id = await user_id_of(async_client, analyst)
    r = await async_client.delete(f"/api/v1/organizations/{org}/members/{analyst_id}", headers=auth(owner))
    assert r.status_code == 204

    r = await async_client.get("/api/v1/ingestion/datasets", headers=auth(analyst), params={"organization_id": org})
    assert r.status_code == 403
    assert "rm-analyst@example.com" not in await _members(async_client, owner, org)


@pytest.mark.asyncio
async def test_any_member_can_leave(async_client):
    owner, org = await register(async_client, "leave-owner@example.com")
    viewer = await add_member(async_client, owner, org, "leaver@example.com", "viewer")
    viewer_id = await user_id_of(async_client, viewer)
    r = await async_client.delete(f"/api/v1/organizations/{org}/members/{viewer_id}", headers=auth(viewer))
    assert r.status_code == 204


@pytest.mark.asyncio
async def test_rename_requires_admin(async_client):
    owner, org = await register(async_client, "rename-owner@example.com", "Old Name")
    viewer = await add_member(async_client, owner, org, "rename-viewer@example.com", "viewer")
    r = await async_client.patch(f"/api/v1/organizations/{org}", headers=auth(viewer), json={"name": "Nope"})
    assert r.status_code == 403
    r = await async_client.patch(f"/api/v1/organizations/{org}", headers=auth(owner), json={"name": "New Name"})
    assert r.status_code == 200
    assert r.json()["name"] == "New Name"


@pytest.mark.asyncio
async def test_register_requires_org_name_or_invite(async_client):
    r = await async_client.post(
        "/api/v1/auth/register", json={"email": "noorg@example.com", "password": PASSWORD, "full_name": "No Org"}
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_unknown_invite_token_is_404(async_client):
    r = await async_client.get("/api/v1/invitations/not-a-real-token-123")
    assert r.status_code == 404
