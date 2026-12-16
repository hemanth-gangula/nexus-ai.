import pytest


async def _register_and_get_org(async_client, email):
    response = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "correct-horse-battery-staple",
            "full_name": "Profiler",
            "organization_name": "Acme Corp",
        },
    )
    access_token = response.json()["access_token"]
    me = await async_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"})
    org_id = me.json()["memberships"][0]["organization_id"]
    return access_token, org_id


@pytest.mark.asyncio
async def test_profile_dataset_after_upload(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))

    token, org_id = await _register_and_get_org(async_client, "profiler@example.com")
    upload = await async_client.post(
        "/api/v1/ingestion/upload",
        headers={"Authorization": f"Bearer {token}"},
        data={"organization_id": org_id},
        files={
            "file": (
                "sales.csv",
                b"region,revenue\nEast,100\nWest,200\nEast,100\n",
                "text/csv",
            )
        },
    )
    dataset_id = upload.json()["dataset"]["id"]

    response = await async_client.get(
        f"/api/v1/profiling/datasets/{dataset_id}",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["row_count"] == 3
    assert body["duplicate_row_count"] == 1
    assert body["quality_score"]["overall_score"] < 100  # duplicate row pulls it down
    assert set(body["quality_score"]["components"].keys()) == {"completeness", "uniqueness", "consistency"}
    column_names = {c["name"] for c in body["columns"]}
    assert column_names == {"region", "revenue"}


@pytest.mark.asyncio
async def test_profile_dataset_requires_membership(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))

    token, org_id = await _register_and_get_org(async_client, "profiler2@example.com")
    upload = await async_client.post(
        "/api/v1/ingestion/upload",
        headers={"Authorization": f"Bearer {token}"},
        data={"organization_id": org_id},
        files={"file": ("sales.csv", b"a,b\n1,2\n", "text/csv")},
    )
    dataset_id = upload.json()["dataset"]["id"]

    other_org_id = "00000000-0000-0000-0000-000000000000"
    response = await async_client.get(
        f"/api/v1/profiling/datasets/{dataset_id}",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": other_org_id},
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_profile_nonexistent_dataset_returns_404(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))

    token, org_id = await _register_and_get_org(async_client, "profiler3@example.com")
    fake_dataset_id = "11111111-1111-1111-1111-111111111111"

    response = await async_client.get(
        f"/api/v1/profiling/datasets/{fake_dataset_id}",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
    )
    assert response.status_code == 404
