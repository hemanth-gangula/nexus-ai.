import pytest

SALES_CSV = (
    b"region,revenue,order_date\n"
    b"East,1000,2026-09-01\nWest,900,2026-09-01\n"
    b"East,1200,2026-10-01\nWest,800,2026-10-01\n"
)


async def _setup(async_client, email, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    register = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "correct-horse-battery-staple",
            "full_name": "Report Tester",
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


@pytest.mark.parametrize("fmt", ["pdf", "excel", "csv", "json"])
@pytest.mark.asyncio
async def test_generate_report_in_every_format_and_download_it(async_client, tmp_path, monkeypatch, fmt):
    token, org_id, dataset_id = await _setup(async_client, f"report-{fmt}@example.com", tmp_path, monkeypatch)

    response = await async_client.post(
        f"/api/v1/reports/datasets/{dataset_id}/generate",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"format": fmt, "metric_column": "revenue", "groupby_column": "region", "date_column": "order_date"},
    )
    assert response.status_code == 201
    report_id = response.json()["id"]

    download = await async_client.get(
        f"/api/v1/reports/{report_id}/download",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
    )
    assert download.status_code == 200
    assert len(download.content) > 0
    if fmt == "pdf":
        assert download.content.startswith(b"%PDF")
    elif fmt == "json":
        import json as json_module

        parsed = json_module.loads(download.content)
        assert parsed["facts"]["kpi"]["total"] == 3900


@pytest.mark.asyncio
async def test_list_reports(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup(async_client, "reportlist@example.com", tmp_path, monkeypatch)
    await async_client.post(
        f"/api/v1/reports/datasets/{dataset_id}/generate",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"format": "json"},
    )
    listing = await async_client.get(
        "/api/v1/reports", headers={"Authorization": f"Bearer {token}"}, params={"organization_id": org_id}
    )
    assert listing.status_code == 200
    assert len(listing.json()) == 1


@pytest.mark.asyncio
async def test_generate_report_requires_membership(async_client, tmp_path, monkeypatch):
    token, _org_id, dataset_id = await _setup(async_client, "reportoutsider@example.com", tmp_path, monkeypatch)
    other_org_id = "00000000-0000-0000-0000-000000000000"

    response = await async_client.post(
        f"/api/v1/reports/datasets/{dataset_id}/generate",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": other_org_id},
        json={"format": "json"},
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_download_nonexistent_report_returns_404(async_client, tmp_path, monkeypatch):
    token, org_id, _dataset_id = await _setup(async_client, "reportnotfound@example.com", tmp_path, monkeypatch)
    fake_report_id = "11111111-1111-1111-1111-111111111111"

    response = await async_client.get(
        f"/api/v1/reports/{fake_report_id}/download",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
    )
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_report_with_a_metric_but_no_date_column(async_client, tmp_path, monkeypatch):
    # Regression: the KPI has no period comparison without a date column, and
    # building the recommendations used to crash on it (500).
    token, org_id, dataset_id = await _setup(async_client, "report-no-date@example.com", tmp_path, monkeypatch)
    response = await async_client.post(
        f"/api/v1/reports/datasets/{dataset_id}/generate",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"format": "json", "metric_column": "revenue"},
    )
    assert response.status_code == 201, response.text
