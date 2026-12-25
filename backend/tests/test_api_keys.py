"""Organization API keys: creation, scope, role caps, revocation, webhooks."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update

from app.models.api_key import ApiKey
from tests.org_helpers import add_member, auth, invite, register, upload_csv, user_id_of

BASE = "/api/v1/organizations/{org}/api-keys"


@pytest.fixture(autouse=True)
def _uploads_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))


async def create_key(client, token, org, role="analyst", name="n8n", **extra):
    return await client.post(BASE.format(org=org), headers=auth(token), json={"name": name, "role": role, **extra})


@pytest.mark.asyncio
async def test_owner_creates_a_key_that_works_and_is_shown_only_once(async_client):
    token, org = await register(async_client, "keys1@example.com")
    r = await create_key(async_client, token, org)
    assert r.status_code == 201, r.text
    secret = r.json()["secret"]
    assert secret.startswith("nxk_") and len(secret) > 40
    assert r.json()["prefix"] == secret[:12]

    listed = await async_client.get(BASE.format(org=org), headers=auth(token))
    assert listed.status_code == 200
    assert listed.json()[0]["prefix"] == secret[:12]
    assert "secret" not in listed.json()[0]

    upload = await upload_csv(async_client, secret, org)
    assert upload.status_code == 201, upload.text
    datasets = await async_client.get(f"/api/v1/ingestion/datasets?organization_id={org}", headers=auth(secret))
    assert datasets.status_code == 200 and len(datasets.json()) == 1

    logs = await async_client.get(f"/api/v1/organizations/{org}/audit-logs", headers=auth(token))
    actions = {e["action"]: e for e in logs.json()["items"]}
    assert actions["api_key.created"]["details"]["role"] == "analyst"
    assert actions["dataset.uploaded"]["details"]["via_api_key"] == secret[:12]
    assert actions["dataset.uploaded"]["actor_email"] == "keys1@example.com"

    keys = (await async_client.get(BASE.format(org=org), headers=auth(token))).json()
    assert keys[0]["last_used_at"] is not None


@pytest.mark.asyncio
async def test_a_key_reaches_only_its_own_organization(async_client):
    token_a, org_a = await register(async_client, "keys2a@example.com", "Org A")
    token_b, org_b = await register(async_client, "keys2b@example.com", "Org B")
    # A is a member of both organizations; the key is for org A only.
    invitation = await invite(async_client, token_b, org_b, "keys2a@example.com", "admin")
    accepted = await async_client.post(
        "/api/v1/invitations/accept", headers=auth(token_a), json={"token": invitation.json()["token"]}
    )
    assert accepted.status_code == 201, accepted.text

    secret = (await create_key(async_client, token_a, org_a)).json()["secret"]
    assert (await async_client.get(f"/api/v1/ingestion/datasets?organization_id={org_a}", headers=auth(secret))).status_code == 200
    other = await async_client.get(f"/api/v1/ingestion/datasets?organization_id={org_b}", headers=auth(secret))
    assert other.status_code == 403


@pytest.mark.asyncio
async def test_a_viewer_key_cannot_change_data(async_client):
    token, org = await register(async_client, "keys3@example.com")
    secret = (await create_key(async_client, token, org, role="viewer")).json()["secret"]
    assert (await upload_csv(async_client, secret, org)).status_code == 403
    assert (await async_client.get(f"/api/v1/ingestion/datasets?organization_id={org}", headers=auth(secret))).status_code == 200


@pytest.mark.asyncio
async def test_a_key_never_exceeds_its_creators_current_role(async_client):
    owner, org = await register(async_client, "keys4@example.com")
    admin = await add_member(async_client, owner, org, "keys4-admin@example.com", "admin")
    secret = (await create_key(async_client, admin, org, role="admin")).json()["secret"]
    assert (await upload_csv(async_client, secret, org)).status_code == 201

    admin_id = await user_id_of(async_client, admin)
    demoted = await async_client.patch(
        f"/api/v1/organizations/{org}/members/{admin_id}", headers=auth(owner), json={"role": "viewer"}
    )
    assert demoted.status_code == 200, demoted.text
    assert (await upload_csv(async_client, secret, org)).status_code == 403

    removed = await async_client.delete(f"/api/v1/organizations/{org}/members/{admin_id}", headers=auth(owner))
    assert removed.status_code == 204
    after = await async_client.get(f"/api/v1/ingestion/datasets?organization_id={org}", headers=auth(secret))
    assert after.status_code == 403


@pytest.mark.asyncio
async def test_revoked_and_expired_keys_are_rejected(async_client, db_session):
    token, org = await register(async_client, "keys5@example.com")
    first = (await create_key(async_client, token, org, name="first")).json()
    second = (await create_key(async_client, token, org, name="second", expires_in_days=30)).json()
    url = f"/api/v1/ingestion/datasets?organization_id={org}"

    revoked = await async_client.delete(f"{BASE.format(org=org)}/{first['id']}", headers=auth(token))
    assert revoked.status_code == 200 and revoked.json()["revoked_at"] is not None
    assert (await async_client.get(url, headers=auth(first["secret"]))).status_code == 401

    assert (await async_client.get(url, headers=auth(second["secret"]))).status_code == 200
    await db_session.execute(
        update(ApiKey)
        .where(ApiKey.id == uuid.UUID(second["id"]))
        .values(expires_at=datetime.now(UTC) - timedelta(minutes=1))
    )
    await db_session.commit()
    assert (await async_client.get(url, headers=auth(second["secret"]))).status_code == 401
    assert (await async_client.get(url, headers=auth("nxk_not-a-real-key"))).status_code == 401


@pytest.mark.asyncio
async def test_a_key_cannot_use_account_people_or_key_endpoints(async_client):
    token, org = await register(async_client, "keys6@example.com")
    secret = (await create_key(async_client, token, org, role="admin")).json()["secret"]
    assert (await async_client.get("/api/v1/auth/me", headers=auth(secret))).status_code == 403
    assert (await async_client.get(f"/api/v1/organizations/{org}/members", headers=auth(secret))).status_code == 403
    assert (await async_client.get(BASE.format(org=org), headers=auth(secret))).status_code == 403
    assert (await create_key(async_client, secret, org)).status_code == 403
    # The signed-in owner still works normally afterwards.
    assert (await async_client.get("/api/v1/auth/me", headers=auth(token))).status_code == 200


@pytest.mark.asyncio
async def test_only_admins_manage_keys_and_never_above_their_own_role(async_client):
    owner, org = await register(async_client, "keys7@example.com")
    analyst = await add_member(async_client, owner, org, "keys7-analyst@example.com", "analyst")
    assert (await create_key(async_client, analyst, org)).status_code == 403
    assert (await async_client.get(BASE.format(org=org), headers=auth(analyst))).status_code == 403
    assert (await create_key(async_client, owner, org, role="owner")).status_code == 422

    _other_token, other_org = await register(async_client, "keys7-other@example.com", "Other")
    key = (await create_key(async_client, owner, org)).json()
    wrong_org = await async_client.delete(f"{BASE.format(org=other_org)}/{key['id']}", headers=auth(owner))
    assert wrong_org.status_code == 403


@pytest.mark.asyncio
async def test_inbound_webhook_accepts_an_analyst_key_of_its_organization(async_client):
    token, org = await register(async_client, "keys8@example.com")
    _other, other_org = await register(async_client, "keys8-other@example.com", "Other")
    analyst_key = (await create_key(async_client, token, org)).json()["secret"]
    viewer_key = (await create_key(async_client, token, org, role="viewer", name="reader")).json()["secret"]
    body = {"workflow_name": "dataset_quality_check", "payload": {"quality_score": 64}}

    ok = await async_client.post(f"/api/v1/automation/webhooks/{org}", headers=auth(analyst_key), json=body)
    assert ok.status_code == 201, ok.text
    assert ok.json()["status"] == "success"

    viewer = await async_client.post(f"/api/v1/automation/webhooks/{org}", headers=auth(viewer_key), json=body)
    assert viewer.status_code == 403
    elsewhere = await async_client.post(f"/api/v1/automation/webhooks/{other_org}", headers=auth(analyst_key), json=body)
    assert elsewhere.status_code == 403
    fake = await async_client.post(f"/api/v1/automation/webhooks/{org}", headers=auth("nxk_fake"), json=body)
    assert fake.status_code == 401
    # Without a key the HMAC signature is still required.
    unsigned = await async_client.post(f"/api/v1/automation/webhooks/{org}", json=body)
    assert unsigned.status_code == 401
