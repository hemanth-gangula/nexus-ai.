import pytest

SALES_CSV = (
    b"region,product,revenue,order_date\n"
    b"East,Widget A,1000,2026-09-01\n"
    b"West,Widget B,1000,2026-09-01\n"
    b"East,Widget A,100,2026-10-01\n"
    b"West,Widget B,900,2026-10-01\n"
)


async def _setup_dataset(async_client, email, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    register = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "correct-horse-battery-staple",
            "full_name": "Analyst",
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


@pytest.mark.asyncio
async def test_dataset_summary_returns_real_descriptive_stats(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup_dataset(async_client, "analyst1@example.com", tmp_path, monkeypatch)

    response = await async_client.get(
        f"/api/v1/analytics/datasets/{dataset_id}/summary",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["descriptive_stats"]["numeric_columns"]["revenue"]["mean"] == 750.0
    assert body["correlation_matrix"]["columns"] == ["revenue"]  # only one numeric column here


@pytest.mark.asyncio
async def test_dataset_kpi_with_period_comparison_and_contributors(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup_dataset(async_client, "analyst2@example.com", tmp_path, monkeypatch)

    response = await async_client.post(
        f"/api/v1/analytics/datasets/{dataset_id}/kpi",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"metric_column": "revenue", "groupby_column": "region", "date_column": "order_date"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3000.0
    assert body["period_comparison"]["trend"] == "decrease"
    assert body["top_contributors_to_change"][0]["group"] == "East"
    assert body["top_contributors_to_change"][0]["delta"] == -900.0


@pytest.mark.asyncio
async def test_dataset_kpi_rejects_invalid_column(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup_dataset(async_client, "analyst3@example.com", tmp_path, monkeypatch)

    response = await async_client.post(
        f"/api/v1/analytics/datasets/{dataset_id}/kpi",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"metric_column": "does_not_exist"},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_dataset_chart_returns_real_plotly_figure(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup_dataset(async_client, "analyst4@example.com", tmp_path, monkeypatch)

    response = await async_client.post(
        f"/api/v1/analytics/datasets/{dataset_id}/chart",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"chart_type": "bar", "x": "region", "y": "revenue"},
    )
    assert response.status_code == 200
    figure = response.json()["figure"]
    assert figure["data"][0]["type"] == "bar"


@pytest.mark.asyncio
async def test_dataset_chart_rejects_unsupported_type(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup_dataset(async_client, "analyst5@example.com", tmp_path, monkeypatch)

    response = await async_client.post(
        f"/api/v1/analytics/datasets/{dataset_id}/chart",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"chart_type": "not_a_chart"},
    )
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_chart_building_does_not_block_the_event_loop(async_client, tmp_path, monkeypatch):
    """A slow chart (cold Plotly, big dataset) must not freeze other requests (BUG_FIX_LOG #20)."""
    import asyncio
    import time

    import app.api.v1.analytics as analytics_api

    token, org_id, dataset_id = await _setup_dataset(async_client, "analyst-slow@example.com", tmp_path, monkeypatch)

    def slow_build_chart(*args, **kwargs):
        time.sleep(1.0)  # synchronous, like Plotly
        return {"data": [], "layout": {}}

    monkeypatch.setattr(analytics_api, "build_chart", slow_build_chart)

    ticks = 0

    async def ticker():
        nonlocal ticks
        while True:
            await asyncio.sleep(0.05)
            ticks += 1

    task = asyncio.create_task(ticker())
    try:
        response = await async_client.post(
            f"/api/v1/analytics/datasets/{dataset_id}/chart",
            headers={"Authorization": f"Bearer {token}"},
            params={"organization_id": org_id},
            json={"chart_type": "bar", "x": "region", "y": "revenue"},
        )
    finally:
        task.cancel()

    assert response.status_code == 200
    # On the event loop the 1s sleep would allow ~0 ticks; off it, ~20.
    assert ticks >= 10
