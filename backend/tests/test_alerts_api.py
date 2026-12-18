import pytest

SALES_CSV_HEADER = b"region,revenue,order_date\n"
SALES_CSV_ROWS = b"".join(
    f"East,{100 + i},2026-0{(i % 9) + 1}-01\n".encode() for i in range(20)
)
SALES_CSV = SALES_CSV_HEADER + SALES_CSV_ROWS + b"West,999999,2026-11-01\n"  # one outlier row


async def _setup(async_client, email, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    register = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "correct-horse-battery-staple",
            "full_name": "Alert Tester",
            "organization_name": "Acme Corp",
        },
    )
    token = register.json()["access_token"]
    me = await async_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    org_id = me.json()["memberships"][0]["organization_id"]

    upload = await async_client.post(
        "/api/v1/ingestion/upload",
        headers={"Authorization": f"Bearer {token}"},
        data={"organization_id": org_id},
        files={"file": ("sales.csv", SALES_CSV, "text/csv")},
    )
    dataset_id = upload.json()["dataset"]["id"]
    return token, org_id, dataset_id


def _auth(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_create_threshold_rule_and_evaluate_triggers(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup(async_client, "alert-threshold@example.com", tmp_path, monkeypatch)

    create = await async_client.post(
        f"/api/v1/alerts/datasets/{dataset_id}/rules",
        headers=_auth(token),
        params={"organization_id": org_id},
        json={
            "name": "Revenue too high",
            "metric_type": "threshold",
            "metric_column": "revenue",
            "aggregation": "sum",
            "condition": "gt",
            "threshold_value": 1000,
            "severity": "critical",
        },
    )
    assert create.status_code == 201
    rule_id = create.json()["id"]
    assert create.json()["is_active"] is True

    evaluate = await async_client.post(
        f"/api/v1/alerts/rules/{rule_id}/evaluate",
        headers=_auth(token),
        params={"organization_id": org_id},
    )
    assert evaluate.status_code == 200
    body = evaluate.json()
    assert body["triggered"] is True
    assert body["event"] is not None
    assert body["event"]["severity"] == "critical"
    assert body["event"]["status"] == "triggered"

    events = await async_client.get(
        "/api/v1/alerts/events", headers=_auth(token), params={"organization_id": org_id}
    )
    assert events.status_code == 200
    assert len(events.json()) == 1


@pytest.mark.asyncio
async def test_threshold_rule_within_bounds_does_not_create_an_event(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup(async_client, "alert-nobreach@example.com", tmp_path, monkeypatch)

    create = await async_client.post(
        f"/api/v1/alerts/datasets/{dataset_id}/rules",
        headers=_auth(token),
        params={"organization_id": org_id},
        json={
            "name": "Revenue impossibly high",
            "metric_type": "threshold",
            "metric_column": "revenue",
            "aggregation": "sum",
            "condition": "gt",
            "threshold_value": 10_000_000,
        },
    )
    rule_id = create.json()["id"]

    evaluate = await async_client.post(
        f"/api/v1/alerts/rules/{rule_id}/evaluate",
        headers=_auth(token),
        params={"organization_id": org_id},
    )
    assert evaluate.status_code == 200
    assert evaluate.json()["triggered"] is False
    assert evaluate.json()["event"] is None

    events = await async_client.get(
        "/api/v1/alerts/events", headers=_auth(token), params={"organization_id": org_id}
    )
    assert events.json() == []


@pytest.mark.asyncio
async def test_create_anomaly_rule_and_evaluate_triggers(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup(async_client, "alert-anomaly@example.com", tmp_path, monkeypatch)

    create = await async_client.post(
        f"/api/v1/alerts/datasets/{dataset_id}/rules",
        headers=_auth(token),
        params={"organization_id": org_id},
        json={
            "name": "Revenue anomaly watch",
            "metric_type": "anomaly",
            "anomaly_columns": ["revenue"],
        },
    )
    assert create.status_code == 201
    rule_id = create.json()["id"]

    evaluate = await async_client.post(
        f"/api/v1/alerts/rules/{rule_id}/evaluate",
        headers=_auth(token),
        params={"organization_id": org_id},
    )
    assert evaluate.status_code == 200
    assert evaluate.json()["triggered"] is True


@pytest.mark.asyncio
async def test_create_rule_rejects_mismatched_shape(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup(async_client, "alert-badshape@example.com", tmp_path, monkeypatch)

    response = await async_client.post(
        f"/api/v1/alerts/datasets/{dataset_id}/rules",
        headers=_auth(token),
        params={"organization_id": org_id},
        json={"name": "Missing fields", "metric_type": "threshold"},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_list_update_and_delete_rule(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup(async_client, "alert-crud@example.com", tmp_path, monkeypatch)

    create = await async_client.post(
        f"/api/v1/alerts/datasets/{dataset_id}/rules",
        headers=_auth(token),
        params={"organization_id": org_id},
        json={
            "name": "Toggle me",
            "metric_type": "threshold",
            "metric_column": "revenue",
            "condition": "gt",
            "threshold_value": 1000,
        },
    )
    rule_id = create.json()["id"]

    listing = await async_client.get(
        "/api/v1/alerts/rules", headers=_auth(token), params={"organization_id": org_id}
    )
    assert len(listing.json()) == 1

    update = await async_client.patch(
        f"/api/v1/alerts/rules/{rule_id}",
        headers=_auth(token),
        params={"organization_id": org_id},
        json={"is_active": False},
    )
    assert update.status_code == 200
    assert update.json()["is_active"] is False

    delete = await async_client.delete(
        f"/api/v1/alerts/rules/{rule_id}",
        headers=_auth(token),
        params={"organization_id": org_id},
    )
    assert delete.status_code == 204

    listing_after = await async_client.get(
        "/api/v1/alerts/rules", headers=_auth(token), params={"organization_id": org_id}
    )
    assert listing_after.json() == []


@pytest.mark.asyncio
async def test_acknowledge_alert_event(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup(async_client, "alert-ack@example.com", tmp_path, monkeypatch)

    create = await async_client.post(
        f"/api/v1/alerts/datasets/{dataset_id}/rules",
        headers=_auth(token),
        params={"organization_id": org_id},
        json={
            "name": "Always triggers",
            "metric_type": "threshold",
            "metric_column": "revenue",
            "condition": "gt",
            "threshold_value": 0,
        },
    )
    rule_id = create.json()["id"]

    evaluate = await async_client.post(
        f"/api/v1/alerts/rules/{rule_id}/evaluate",
        headers=_auth(token),
        params={"organization_id": org_id},
    )
    event_id = evaluate.json()["event"]["id"]

    ack = await async_client.patch(
        f"/api/v1/alerts/events/{event_id}",
        headers=_auth(token),
        params={"organization_id": org_id},
        json={"status": "acknowledged"},
    )
    assert ack.status_code == 200
    assert ack.json()["status"] == "acknowledged"


@pytest.mark.asyncio
async def test_alert_endpoints_require_membership(async_client, tmp_path, monkeypatch):
    token, _org_id, dataset_id = await _setup(async_client, "alert-outsider@example.com", tmp_path, monkeypatch)
    other_org_id = "00000000-0000-0000-0000-000000000000"

    response = await async_client.post(
        f"/api/v1/alerts/datasets/{dataset_id}/rules",
        headers=_auth(token),
        params={"organization_id": other_org_id},
        json={
            "name": "Should not be allowed",
            "metric_type": "threshold",
            "metric_column": "revenue",
            "condition": "gt",
            "threshold_value": 0,
        },
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_evaluate_nonexistent_rule_returns_404(async_client, tmp_path, monkeypatch):
    token, org_id, _dataset_id = await _setup(async_client, "alert-notfound@example.com", tmp_path, monkeypatch)
    fake_rule_id = "11111111-1111-1111-1111-111111111111"

    response = await async_client.post(
        f"/api/v1/alerts/rules/{fake_rule_id}/evaluate",
        headers=_auth(token),
        params={"organization_id": org_id},
    )
    assert response.status_code == 404
