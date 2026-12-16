import pytest


async def _register_and_get_org(async_client, email="uploader@example.com"):
    response = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "correct-horse-battery-staple",
            "full_name": "Uploader",
            "organization_name": "Acme Corp",
        },
    )
    access_token = response.json()["access_token"]
    me = await async_client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {access_token}"})
    org_id = me.json()["memberships"][0]["organization_id"]
    return access_token, org_id


@pytest.mark.asyncio
async def test_upload_valid_csv_creates_dataset(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))

    token, org_id = await _register_and_get_org(async_client)
    csv_content = b"region,revenue\nEast,100\nWest,200\n"

    response = await async_client.post(
        "/api/v1/ingestion/upload",
        headers={"Authorization": f"Bearer {token}"},
        data={"organization_id": org_id},
        files={"file": ("sales.csv", csv_content, "text/csv")},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["dataset"]["status"] == "ready"
    assert body["dataset"]["row_count"] == 2
    assert body["dataset"]["column_count"] == 2
    assert body["import_record"]["status"] == "success"


@pytest.mark.asyncio
async def test_upload_rejects_unsupported_file_type_without_crashing(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))

    token, org_id = await _register_and_get_org(async_client, email="badfile@example.com")

    response = await async_client.post(
        "/api/v1/ingestion/upload",
        headers={"Authorization": f"Bearer {token}"},
        data={"organization_id": org_id},
        files={"file": ("notes.txt", b"hello world", "text/plain")},
    )
    assert response.status_code == 201  # the *request* succeeds; the *import* is recorded as failed
    body = response.json()
    assert body["dataset"] is None
    assert body["import_record"]["status"] == "failed"
    assert body["import_record"]["error_count"] == 1


@pytest.mark.asyncio
async def test_upload_requires_organization_membership(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))

    token, _org_id = await _register_and_get_org(async_client, email="outsider@example.com")
    other_org_uuid = "00000000-0000-0000-0000-000000000000"

    response = await async_client.post(
        "/api/v1/ingestion/upload",
        headers={"Authorization": f"Bearer {token}"},
        data={"organization_id": other_org_uuid},
        files={"file": ("sales.csv", b"a,b\n1,2\n", "text/csv")},
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_upload_then_preview_round_trip(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))

    token, org_id = await _register_and_get_org(async_client, email="preview@example.com")
    upload = await async_client.post(
        "/api/v1/ingestion/upload",
        headers={"Authorization": f"Bearer {token}"},
        data={"organization_id": org_id},
        files={"file": ("sales.csv", b"region,revenue\nEast,100\nWest,200\n", "text/csv")},
    )
    dataset_id = upload.json()["dataset"]["id"]

    preview = await async_client.get(
        "/api/v1/ingestion/datasets/" + dataset_id + "/preview",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
    )
    assert preview.status_code == 200
    body = preview.json()
    assert body["columns"] == ["region", "revenue"]
    assert body["total_rows"] == 2
    assert len(body["rows"]) == 2
