"""Role enforcement on existing (Modules 1-11) endpoints - before Module 12,
every endpoint only checked membership, so a viewer could upload, delete
and trigger automation."""

import pytest

from app.models.membership import OrgRole
from app.security.rbac import role_at_least
from tests.org_helpers import add_member, auth, register, upload_csv


def test_role_hierarchy():
    assert role_at_least(OrgRole.OWNER, OrgRole.ADMIN)
    assert role_at_least(OrgRole.ANALYST, OrgRole.ANALYST)
    assert not role_at_least(OrgRole.VIEWER, OrgRole.ANALYST)
    assert not role_at_least(OrgRole.ADMIN, OrgRole.OWNER)


@pytest.fixture()
def uploads_to_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))


@pytest.mark.asyncio
async def test_viewer_can_read_but_not_write(async_client, uploads_to_tmp):
    owner, org = await register(async_client, "rbac-owner1@example.com")
    assert (await upload_csv(async_client, owner, org)).status_code == 201
    viewer = await add_member(async_client, owner, org, "rbac-viewer1@example.com", "viewer")

    listed = await async_client.get("/api/v1/ingestion/datasets", headers=auth(viewer), params={"organization_id": org})
    assert listed.status_code == 200
    assert len(listed.json()) == 1

    upload = await upload_csv(async_client, viewer, org)
    assert upload.status_code == 403
    assert "requires the 'analyst' role" in upload.json()["detail"]

    request_trigger = await async_client.post(
        "/api/v1/automation/trigger",
        headers=auth(viewer),
        params={"organization_id": org},
        json={"workflow_name": "x", "workflow_path": "x"},
    )
    assert request_trigger.status_code == 403


@pytest.mark.asyncio
async def test_analyst_can_write_but_cannot_approve_external_automation(async_client, uploads_to_tmp):
    owner, org = await register(async_client, "rbac-owner2@example.com")
    analyst = await add_member(async_client, owner, org, "rbac-analyst2@example.com", "analyst")

    assert (await upload_csv(async_client, analyst, org)).status_code == 201

    requested = await async_client.post(
        "/api/v1/automation/trigger",
        headers=auth(analyst),
        params={"organization_id": org},
        json={"workflow_name": "x", "workflow_path": "x"},
    )
    assert requested.status_code == 201
    assert requested.json()["status"] == "pending_approval"

    approved = await async_client.post(
        "/api/v1/automation/trigger",
        headers=auth(analyst),
        params={"organization_id": org},
        json={"workflow_name": "x", "workflow_path": "x", "approved": True},
    )
    assert approved.status_code == 403
    assert "requires the 'admin' role" in approved.json()["detail"]


@pytest.mark.asyncio
async def test_admin_can_approve_automation(async_client):
    owner, org = await register(async_client, "rbac-owner3@example.com")
    admin = await add_member(async_client, owner, org, "rbac-admin3@example.com", "admin")
    approved = await async_client.post(
        "/api/v1/automation/trigger",
        headers=auth(admin),
        params={"organization_id": org},
        json={"workflow_name": "x", "workflow_path": "x", "approved": True},
    )
    # Allowed through RBAC; no n8n is reachable in tests, so the execution is
    # honestly recorded as failed (or success if a poster were injected).
    assert approved.status_code == 201
    assert approved.json()["status"] in {"failed", "success"}


@pytest.mark.asyncio
async def test_non_member_is_rejected_regardless_of_role_elsewhere(async_client):
    _, org_a = await register(async_client, "rbac-a@example.com", "Org A")
    outsider, _ = await register(async_client, "rbac-b@example.com", "Org B")  # owner of B
    r = await async_client.get("/api/v1/ingestion/datasets", headers=auth(outsider), params={"organization_id": org_a})
    assert r.status_code == 403
    assert r.json()["detail"] == "You are not a member of this organization"
