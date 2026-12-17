import pytest


def _forecast_csv() -> bytes:
    lines = ["order_date,revenue"]
    for month in range(1, 9):
        lines.append(f"2026-{month:02d}-01,{1000 + month * 150}")
    return ("\n".join(lines) + "\n").encode()


def _anomaly_csv() -> bytes:
    lines = ["revenue,units"]
    for i in range(20):
        lines.append(f"{100 + i},{10 + i}")
    lines.append("100000,1")
    return ("\n".join(lines) + "\n").encode()


async def _setup(async_client, email, tmp_path, monkeypatch, csv_bytes, filename="data.csv"):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    register = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "correct-horse-battery-staple",
            "full_name": "ML Tester",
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
        files={"file": (filename, csv_bytes, "text/csv")},
    )
    dataset_id = upload.json()["dataset"]["id"]
    return token, org_id, dataset_id


@pytest.mark.asyncio
async def test_forecast_endpoint_returns_observed_and_forecast_points(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup(
        async_client, "mlforecast@example.com", tmp_path, monkeypatch, _forecast_csv()
    )
    response = await async_client.post(
        f"/api/v1/ml/datasets/{dataset_id}/forecast",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"date_column": "order_date", "metric_column": "revenue", "periods_ahead": 2},
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["history"]) == 8
    assert len(body["forecast"]) == 2
    assert all(p["kind"] == "forecast" for p in body["forecast"])


@pytest.mark.asyncio
async def test_forecast_endpoint_rejects_insufficient_data(async_client, tmp_path, monkeypatch):
    short_csv = b"order_date,revenue\n2026-01-01,100\n2026-02-01,200\n"
    token, org_id, dataset_id = await _setup(
        async_client, "mlforecastshort@example.com", tmp_path, monkeypatch, short_csv
    )
    response = await async_client.post(
        f"/api/v1/ml/datasets/{dataset_id}/forecast",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"date_column": "order_date", "metric_column": "revenue"},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_anomaly_endpoint_flags_the_planted_outlier(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup(
        async_client, "mlanomaly@example.com", tmp_path, monkeypatch, _anomaly_csv()
    )
    response = await async_client.post(
        f"/api/v1/ml/datasets/{dataset_id}/anomalies",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"columns": ["revenue", "units"]},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["anomaly_count"] >= 1
    assert any(a["row_index"] == 20 for a in body["anomalies"])


@pytest.mark.asyncio
async def test_segmentation_endpoint_groups_real_rows(async_client, tmp_path, monkeypatch):
    lines = ["revenue,frequency"]
    for i in range(10):
        lines.append(f"{10 + i},{1 + i % 2}")
    for i in range(10):
        lines.append(f"{1000 + i},{20 + i % 2}")
    csv_bytes = ("\n".join(lines) + "\n").encode()

    token, org_id, dataset_id = await _setup(async_client, "mlsegment@example.com", tmp_path, monkeypatch, csv_bytes)
    response = await async_client.post(
        f"/api/v1/ml/datasets/{dataset_id}/segments",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"columns": ["revenue", "frequency"], "n_clusters": 2},
    )
    assert response.status_code == 200
    body = response.json()
    assert len(body["cluster_profiles"]) == 2
    assert len(body["row_cluster_assignments"]) == 20


@pytest.mark.asyncio
async def test_ml_endpoints_require_membership(async_client, tmp_path, monkeypatch):
    token, _org_id, dataset_id = await _setup(
        async_client, "mloutsider@example.com", tmp_path, monkeypatch, _forecast_csv()
    )
    other_org_id = "00000000-0000-0000-0000-000000000000"
    response = await async_client.post(
        f"/api/v1/ml/datasets/{dataset_id}/forecast",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": other_org_id},
        json={"date_column": "order_date", "metric_column": "revenue"},
    )
    assert response.status_code == 403
