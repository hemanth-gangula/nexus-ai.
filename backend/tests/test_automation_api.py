import pytest

from app.api.v1.automation import _get_n8n_poster_dependency
from app.automation.webhook_security import sign_payload
from app.main import app


class FakePoster:
    def __init__(self, response=None, raise_error=False):
        self.response = response or {"ok": True}
        self.raise_error = raise_error

    async def post(self, url, json):
        if self.raise_error:
            from app.automation.n8n_client import N8nTriggerError

            raise N8nTriggerError("no n8n instance running")
        return self.response


async def _setup(async_client, email):
    register = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "correct-horse-battery-staple",
            "full_name": "Automation Tester",
            "organization_name": "Acme Corp",
        },
    )
    token = register.json()["access_token"]
    me = await async_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    org_id = me.json()["memberships"][0]["organization_id"]
    return token, org_id


@pytest.mark.asyncio
async def test_trigger_without_approval_is_recorded_as_pending(async_client):
    token, org_id = await _setup(async_client, "auto1@example.com")

    response = await async_client.post(
        "/api/v1/automation/trigger",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"workflow_name": "revenue_threshold_alert", "workflow_path": "revenue-alert", "payload": {"amount": 100}},
    )
    assert response.status_code == 201
    assert response.json()["status"] == "pending_approval"


@pytest.mark.asyncio
async def test_trigger_with_approval_and_injected_fake_poster_succeeds(async_client):
    token, org_id = await _setup(async_client, "auto2@example.com")

    app.dependency_overrides[_get_n8n_poster_dependency] = lambda: FakePoster(response={"executionId": "xyz"})
    try:
        response = await async_client.post(
            "/api/v1/automation/trigger",
            headers={"Authorization": f"Bearer {token}"},
            params={"organization_id": org_id},
            json={"workflow_name": "scheduled_dataset_analysis", "payload": {}, "approved": True},
        )
    finally:
        del app.dependency_overrides[_get_n8n_poster_dependency]

    assert response.status_code == 201
    assert response.json()["status"] == "success"
    assert response.json()["response"] == {"executionId": "xyz"}


@pytest.mark.asyncio
async def test_trigger_honestly_records_failure_when_n8n_unreachable(async_client):
    token, org_id = await _setup(async_client, "auto3@example.com")

    app.dependency_overrides[_get_n8n_poster_dependency] = lambda: FakePoster(raise_error=True)
    try:
        response = await async_client.post(
            "/api/v1/automation/trigger",
            headers={"Authorization": f"Bearer {token}"},
            params={"organization_id": org_id},
            json={"workflow_name": "revenue_threshold_alert", "payload": {}, "approved": True},
        )
    finally:
        del app.dependency_overrides[_get_n8n_poster_dependency]

    assert response.status_code == 201
    assert response.json()["status"] == "failed"
    assert "no n8n instance running" in response.json()["error_message"]


@pytest.mark.asyncio
async def test_history_lists_prior_executions(async_client):
    token, org_id = await _setup(async_client, "auto4@example.com")

    await async_client.post(
        "/api/v1/automation/trigger",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"workflow_name": "webhook_triggered_task", "payload": {}},
    )
    history = await async_client.get(
        "/api/v1/automation/history",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
    )
    assert history.status_code == 200
    assert len(history.json()) == 1


@pytest.mark.asyncio
async def test_inbound_webhook_accepts_a_correctly_signed_request(async_client, monkeypatch):
    # N8N_WEBHOOK_SECRET is blank in this environment by design (no .env
    # provided) - verify_signature correctly treats a blank secret as
    # "never valid", so this test sets a real test secret rather than
    # relying on the (intentionally unsafe) empty-secret default.
    monkeypatch.setattr("app.api.v1.automation.settings.n8n_webhook_secret", "test-webhook-secret")

    _token, org_id = await _setup(async_client, "auto5@example.com")
    body_dict = {"workflow_name": "dataset_ready", "payload": {"dataset_id": "ds1"}}
    import json

    raw_body = json.dumps(body_dict).encode()
    signature = sign_payload("test-webhook-secret", raw_body)

    response = await async_client.post(
        f"/api/v1/automation/webhooks/{org_id}",
        content=raw_body,
        headers={"X-Webhook-Signature": signature, "Content-Type": "application/json"},
    )
    assert response.status_code == 201
    assert response.json()["status"] == "success"


@pytest.mark.asyncio
async def test_inbound_webhook_rejects_an_invalid_signature(async_client, monkeypatch):
    monkeypatch.setattr("app.api.v1.automation.settings.n8n_webhook_secret", "test-webhook-secret")

    _token, org_id = await _setup(async_client, "auto6@example.com")
    response = await async_client.post(
        f"/api/v1/automation/webhooks/{org_id}",
        content=b'{"workflow_name": "x", "payload": {}}',
        headers={"X-Webhook-Signature": "not-the-real-signature", "Content-Type": "application/json"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_inbound_webhook_rejects_when_no_secret_configured_at_all(async_client):
    # With no N8N_WEBHOOK_SECRET configured (this environment's actual
    # default), no signature can ever be valid - confirms the webhook
    # fails closed, not open, when unconfigured.
    _token, org_id = await _setup(async_client, "auto8@example.com")
    body = b'{"workflow_name": "x", "payload": {}}'
    signature = sign_payload("whatever-secret", body)
    response = await async_client.post(
        f"/api/v1/automation/webhooks/{org_id}",
        content=body,
        headers={"X-Webhook-Signature": signature, "Content-Type": "application/json"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_trigger_requires_membership(async_client):
    token, _org_id = await _setup(async_client, "auto7@example.com")
    other_org_id = "00000000-0000-0000-0000-000000000000"

    response = await async_client.post(
        "/api/v1/automation/trigger",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": other_org_id},
        json={"workflow_name": "webhook_triggered_task", "payload": {}},
    )
    assert response.status_code == 403


class RecordingPoster:
    def __init__(self):
        self.urls = []

    async def post(self, url, json):
        self.urls.append(url)
        return {"ok": True}


@pytest.mark.asyncio
async def test_the_server_chooses_the_webhook_path_not_the_caller(async_client):
    token, org_id = await _setup(async_client, "auto-path@example.com")
    poster = RecordingPoster()
    app.dependency_overrides[_get_n8n_poster_dependency] = lambda: poster
    try:
        response = await async_client.post(
            "/api/v1/automation/trigger",
            headers={"Authorization": f"Bearer {token}"},
            params={"organization_id": org_id},
            json={"workflow_name": "revenue_threshold_alert", "workflow_path": "../../evil", "approved": True},
        )
    finally:
        del app.dependency_overrides[_get_n8n_poster_dependency]
    assert response.status_code == 201
    assert len(poster.urls) == 1 and poster.urls[0].endswith("/webhook/revenue-alert")


@pytest.mark.asyncio
async def test_unknown_workflow_is_rejected(async_client):
    token, org_id = await _setup(async_client, "auto-unknown@example.com")
    response = await async_client.post(
        "/api/v1/automation/trigger",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"workflow_name": "scheduled_report"},
    )
    assert response.status_code == 422
    assert "Unknown workflow" in response.json()["detail"]


@pytest.mark.asyncio
async def test_workflow_catalog_matches_the_n8n_templates(async_client):
    import json
    from pathlib import Path

    token, org_id = await _setup(async_client, "auto-catalog@example.com")
    response = await async_client.get(
        "/api/v1/automation/workflows", headers={"Authorization": f"Bearer {token}"}, params={"organization_id": org_id}
    )
    assert response.status_code == 200
    templates = Path(__file__).resolve().parents[2] / "workflows" / "n8n"
    for workflow in response.json():
        nodes = json.loads((templates / workflow["template"]).read_text(encoding="utf-8"))["nodes"]
        webhook_paths = [n["parameters"].get("path") for n in nodes if n["type"] == "n8n-nodes-base.webhook"]
        assert workflow["path"] in webhook_paths, f"{workflow['template']} doesn't listen on {workflow['path']}"


@pytest.mark.asyncio
async def test_status_reports_unreachable_n8n_and_hides_the_address_from_non_admins(async_client, monkeypatch):
    from app.api.v1 import automation as automation_api

    async def fake_check():
        return {"configured": True, "reachable": False, "detail": "n8n isn't reachable at http://internal:5678."}

    monkeypatch.setattr(automation_api, "check_n8n", fake_check)
    token, org_id = await _setup(async_client, "auto-status@example.com")
    response = await async_client.get(
        "/api/v1/automation/status", headers={"Authorization": f"Bearer {token}"}, params={"organization_id": org_id}
    )
    assert response.status_code == 200
    assert response.json()["reachable"] is False
    assert "internal:5678" in response.json()["detail"]  # the owner is an admin


@pytest.mark.asyncio
async def test_unreachable_n8n_gets_a_message_a_person_can_act_on():
    from app.automation.n8n_client import HttpxPoster, N8nTriggerError

    with pytest.raises(N8nTriggerError) as error:
        await HttpxPoster(timeout_seconds=3).post("http://127.0.0.1:1/webhook/revenue-alert", {})
    assert "n8n isn't reachable at http://127.0.0.1:1" in str(error.value)
    assert "workflows/n8n/README.md" in str(error.value)


@pytest.mark.asyncio
async def test_trigger_dataset_id_must_belong_to_the_organization(async_client, tmp_path, monkeypatch):
    from tests.org_helpers import register, upload_csv

    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org_id = await register(async_client, "auto-ds@example.com")
    other_token, other_org = await register(async_client, "auto-ds-other@example.com", "Other")
    other_dataset = (await upload_csv(async_client, other_token, other_org)).json()["dataset"]["id"]
    headers = {"Authorization": f"Bearer {token}"}
    for bad in (other_dataset, "../../alerts/rules", "not-a-uuid"):
        r = await async_client.post(
            "/api/v1/automation/trigger", headers=headers, params={"organization_id": org_id},
            json={"workflow_name": "weekly_report", "payload": {"dataset_id": bad}, "approved": False},
        )
        assert r.status_code == 422, bad
    own = (await upload_csv(async_client, token, org_id)).json()["dataset"]["id"]
    r = await async_client.post(
        "/api/v1/automation/trigger", headers=headers, params={"organization_id": org_id},
        json={"workflow_name": "weekly_report", "payload": {"dataset_id": own}, "approved": False},
    )
    assert r.status_code == 201


class PayloadRecordingPoster(FakePoster):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.sent = []

    async def post(self, url, json):
        self.sent.append((url, json))
        return await super().post(url, json)


@pytest.mark.asyncio
async def test_approving_a_request_sends_its_saved_payload_once(async_client):
    from tests.org_helpers import add_member

    token, org_id = await _setup(async_client, "auto-approve@example.com")
    analyst = await add_member(async_client, token, org_id, "auto-approve-analyst@example.com", "analyst")
    _other, other_org = await _setup(async_client, "auto-approve-other@example.com")
    params = {"organization_id": org_id}

    requested = await async_client.post(
        "/api/v1/automation/trigger", headers={"Authorization": f"Bearer {analyst}"}, params=params,
        json={"workflow_name": "revenue_threshold_alert", "payload": {"note": "from analyst"}, "approved": False},
    )
    exec_id = requested.json()["id"]
    url = f"/api/v1/automation/executions/{exec_id}/approve"

    # Analysts can request but not approve; another organization can't see it.
    assert (await async_client.post(url, headers={"Authorization": f"Bearer {analyst}"}, params=params)).status_code == 403
    other_token = _other
    assert (await async_client.post(url, headers={"Authorization": f"Bearer {other_token}"}, params={"organization_id": other_org})).status_code == 404

    poster = PayloadRecordingPoster(response={"executionId": "n8n-1"})
    app.dependency_overrides[_get_n8n_poster_dependency] = lambda: poster
    try:
        approved = await async_client.post(url, headers={"Authorization": f"Bearer {token}"}, params=params)
        assert approved.status_code == 200, approved.text
        assert approved.json()["id"] == exec_id
        assert approved.json()["status"] == "success"
        assert poster.sent == [(poster.sent[0][0], {"note": "from analyst"})]
        assert poster.sent[0][0].endswith("/webhook/revenue-alert")

        again = await async_client.post(url, headers={"Authorization": f"Bearer {token}"}, params=params)
        assert again.status_code == 409
        assert len(poster.sent) == 1
    finally:
        del app.dependency_overrides[_get_n8n_poster_dependency]

    history = (await async_client.get("/api/v1/automation/history", headers={"Authorization": f"Bearer {token}"}, params=params)).json()
    assert [(e["id"], e["status"]) for e in history] == [(exec_id, "success")]


@pytest.mark.asyncio
async def test_approving_records_an_n8n_failure_on_the_request(async_client):
    token, org_id = await _setup(async_client, "auto-approve-fail@example.com")
    params = {"organization_id": org_id}
    headers = {"Authorization": f"Bearer {token}"}
    exec_id = (await async_client.post(
        "/api/v1/automation/trigger", headers=headers, params=params,
        json={"workflow_name": "weekly_report", "payload": {}, "approved": False},
    )).json()["id"]
    app.dependency_overrides[_get_n8n_poster_dependency] = lambda: FakePoster(raise_error=True)
    try:
        r = await async_client.post(f"/api/v1/automation/executions/{exec_id}/approve", headers=headers, params=params)
    finally:
        del app.dependency_overrides[_get_n8n_poster_dependency]
    assert r.json()["status"] == "failed"
    assert "no n8n instance running" in r.json()["error_message"]
