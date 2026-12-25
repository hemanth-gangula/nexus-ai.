"""ML model registry: saved versions, method comparison, forecast accuracy."""

import pytest

from tests.org_helpers import add_member, auth, register


def _csv(months: dict[str, float]) -> bytes:
    # Two rows per month, each half of the month's total; units vary per row.
    lines = ["order_date,revenue,units"]
    for i, (month, total) in enumerate(months.items()):
        lines.append(f"{month}-05,{total / 2},{10 + i}")
        lines.append(f"{month}-20,{total / 2},{30 - i}")
    return ("\n".join(lines) + "\n").encode()


# A perfect straight line: 100, 110, ... 150.
FIRST_HALF = {f"2026-0{m}": 100 + 10 * (m - 1) for m in range(1, 7)}
# Later upload: July on the line (160), August above it (180 instead of 170).
NEWER = {**FIRST_HALF, "2026-07": 160, "2026-08": 180}


@pytest.fixture(autouse=True)
def _uploads_in_tmp(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))


async def _upload(client, token, org, name, content):
    r = await client.post(
        "/api/v1/ingestion/upload", headers=auth(token), data={"organization_id": org},
        files={"file": (name, content, "text/csv")},
    )
    assert r.status_code == 201, r.text
    return r.json()["dataset"]["id"]


async def _save(client, token, org, dataset_id, kind, parameters, **extra):
    return await client.post(
        f"/api/v1/ml/datasets/{dataset_id}/models", headers=auth(token), params={"organization_id": org},
        json={"kind": kind, "parameters": parameters, **extra},
    )


FORECAST = {"date_column": "order_date", "metric_column": "revenue", "periods_ahead": 3}


@pytest.mark.asyncio
async def test_forecast_methods_are_compared_on_the_same_held_out_periods(async_client):
    token, org = await register(async_client, "ml-reg1@example.com")
    ds = await _upload(async_client, token, org, "h1.csv", _csv(FIRST_HALF))
    r = await async_client.post(
        f"/api/v1/ml/datasets/{ds}/forecast/compare", headers=auth(token), params={"organization_id": org},
        json={"date_column": "order_date", "metric_column": "revenue"},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    scores = {m["method"]: m["mae"] for m in body["methods"]}
    # Straight line: the trend is exact, last value misses by one step (10), the 3-period mean by two (20).
    assert scores == {"linear_trend": 0.0, "naive": 10.0, "moving_average": 20.0}
    assert body["best_method"] == "linear_trend"
    assert all(m["periods"] == 3 for m in body["methods"])

    naive = await async_client.post(
        f"/api/v1/ml/datasets/{ds}/forecast", headers=auth(token), params={"organization_id": org},
        json={**FORECAST, "method": "naive"},
    )
    assert naive.json()["method"] == "naive"
    assert [p["value"] for p in naive.json()["forecast"]] == [150.0, 150.0, 150.0]


@pytest.mark.asyncio
async def test_saving_runs_on_the_server_and_counts_versions(async_client):
    token, org = await register(async_client, "ml-reg2@example.com")
    ds = await _upload(async_client, token, org, "h1.csv", _csv(FIRST_HALF))

    first = await _save(async_client, token, org, ds, "forecast", FORECAST, note="baseline")
    assert first.status_code == 201, first.text
    m = first.json()
    assert (m["version"], m["name"], m["method"], m["note"]) == (1, "revenue forecast", "linear_trend", "baseline")
    assert m["metrics"]["rolling_mae"] == 0.0 and m["metrics"]["history_periods"] == 6
    assert [p["period"] for p in m["result"]["forecast"]] == ["2026-07", "2026-08", "2026-09"]
    assert m["dataset_rows"] == 12

    second = (await _save(async_client, token, org, ds, "forecast", {**FORECAST, "method": "naive"})).json()
    assert second["version"] == 2
    # Another target starts its own count.
    units = (await _save(async_client, token, org, ds, "forecast", {**FORECAST, "metric_column": "units"})).json()
    assert units["version"] == 1

    anomaly = await _save(async_client, token, org, ds, "anomaly", {"columns": ["units", "revenue"]})
    assert anomaly.status_code == 201, anomaly.text
    assert anomaly.json()["target"] == "revenue,units"
    seg = await _save(async_client, token, org, ds, "segmentation", {"columns": ["units", "revenue"], "n_clusters": 2})
    assert seg.status_code == 201, seg.text
    assert "row_cluster_assignments" not in seg.json()["result"]
    assert seg.json()["metrics"]["n_clusters"] == 2

    listed = (await async_client.get("/api/v1/ml/models", headers=auth(token), params={"organization_id": org, "dataset_id": ds})).json()
    assert len(listed) == 5 and "result" not in listed[0]
    only_forecasts = (await async_client.get("/api/v1/ml/models", headers=auth(token), params={"organization_id": org, "kind": "forecast"})).json()
    assert len(only_forecasts) == 3

    log = (await async_client.get(f"/api/v1/organizations/{org}/audit-logs", headers=auth(token), params={"action": "ml_model.saved"})).json()
    assert len(log["items"]) == 5


@pytest.mark.asyncio
async def test_bad_parameters_and_bad_data_are_rejected(async_client):
    token, org = await register(async_client, "ml-reg3@example.com")
    ds = await _upload(async_client, token, org, "h1.csv", _csv(FIRST_HALF))
    assert (await _save(async_client, token, org, ds, "forecast", {**FORECAST, "method": "magic"})).status_code == 422
    assert (await _save(async_client, token, org, ds, "forecast", {**FORECAST, "metric_column": "nope"})).status_code == 422
    assert (await _save(async_client, token, org, ds, "segmentation", {"columns": []})).status_code == 422
    short = await _upload(async_client, token, org, "short.csv", _csv({"2026-01": 1, "2026-02": 2}))
    too_short = await _save(async_client, token, org, short, "forecast", FORECAST)
    assert too_short.status_code == 422 and "at least" in too_short.json()["detail"]
    listed = (await async_client.get("/api/v1/ml/models", headers=auth(token), params={"organization_id": org})).json()
    assert listed == []


@pytest.mark.asyncio
async def test_a_saved_forecast_is_checked_against_newer_data(async_client):
    token, org = await register(async_client, "ml-reg4@example.com")
    ds = await _upload(async_client, token, org, "h1.csv", _csv(FIRST_HALF))
    newer = await _upload(async_client, token, org, "through-august.csv", _csv(NEWER))
    model = (await _save(async_client, token, org, ds, "forecast", FORECAST)).json()
    url = f"/api/v1/ml/models/{model['id']}/accuracy"

    same = (await async_client.get(url, headers=auth(token), params={"organization_id": org})).json()
    assert same["periods_observed"] == 0 and same["mae"] is None
    assert "Upload newer data" in same["note"]

    r = await async_client.get(url, headers=auth(token), params={"organization_id": org, "against_dataset_id": newer})
    assert r.status_code == 200, r.text
    acc = r.json()
    assert acc["against_dataset_name"] == "through-august.csv"
    assert (acc["periods_forecast"], acc["periods_observed"]) == (3, 2)
    by_period = {p["period"]: p for p in acc["points"]}
    assert by_period["2026-07"]["error"] == 0.0
    assert by_period["2026-08"]["error"] == -10.0  # predicted 170, actual 180
    assert by_period["2026-09"]["actual"] is None
    assert acc["mae"] == 5.0

    # A dataset without the forecast's columns can't be used.
    other = await _upload(async_client, token, org, "other.csv", b"a,b\n1,2\n3,4\n")
    bad = await async_client.get(url, headers=auth(token), params={"organization_id": org, "against_dataset_id": other})
    assert bad.status_code == 422


@pytest.mark.asyncio
async def test_roles_and_organizations(async_client):
    token, org = await register(async_client, "ml-reg5@example.com")
    viewer = await add_member(async_client, token, org, "ml-reg5-viewer@example.com", "viewer")
    other_token, other_org = await register(async_client, "ml-reg5-other@example.com", "Other")
    ds = await _upload(async_client, token, org, "h1.csv", _csv(FIRST_HALF))
    model = (await _save(async_client, token, org, ds, "forecast", FORECAST)).json()
    params = {"organization_id": org}

    # Viewers can look and compare, not save, rename or delete.
    assert (await _save(async_client, viewer, org, ds, "forecast", FORECAST)).status_code == 403
    assert (await async_client.get(f"/api/v1/ml/models/{model['id']}", headers=auth(viewer), params=params)).status_code == 200
    assert (await async_client.patch(f"/api/v1/ml/models/{model['id']}", headers=auth(viewer), params=params, json={"name": "x"})).status_code == 403
    assert (await async_client.delete(f"/api/v1/ml/models/{model['id']}", headers=auth(viewer), params=params)).status_code == 403

    # Another organization sees nothing, even with the id, and can't use its own dataset against it.
    other_params = {"organization_id": other_org}
    assert (await async_client.get(f"/api/v1/ml/models/{model['id']}", headers=auth(other_token), params=other_params)).status_code == 404
    other_ds = await _upload(async_client, other_token, other_org, "x.csv", _csv(NEWER))
    cross = await async_client.get(
        f"/api/v1/ml/models/{model['id']}/accuracy", headers=auth(token), params={**params, "against_dataset_id": other_ds}
    )
    assert cross.status_code == 404

    renamed = await async_client.patch(f"/api/v1/ml/models/{model['id']}", headers=auth(token), params=params, json={"name": "Q3 plan", "note": "for review"})
    assert (renamed.json()["name"], renamed.json()["note"]) == ("Q3 plan", "for review")
    assert (await async_client.delete(f"/api/v1/ml/models/{model['id']}", headers=auth(token), params=params)).status_code == 204
    assert (await async_client.get("/api/v1/ml/models", headers=auth(token), params=params)).json() == []
