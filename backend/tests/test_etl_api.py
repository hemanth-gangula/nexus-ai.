import pytest

# The two "east" rows are distinct raw strings (different case/whitespace) so
# ingestion sees no exact duplicates (valid_rows == 3) - they only become
# duplicates of each other after ETL's standardize_text step, which is the
# scenario these tests are meant to exercise.
RAW_CSV = b"Region,revenue\n East,100\nEAST ,100\nwest ,200\n"


async def _setup(async_client, email, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    register = await async_client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "correct-horse-battery-staple",
            "full_name": "ETL Tester",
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
        files={"file": ("sales.csv", RAW_CSV, "text/csv")},
    )
    dataset_id = upload.json()["dataset"]["id"]
    return token, org_id, dataset_id


@pytest.mark.asyncio
async def test_preview_does_not_persist_anything(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup(async_client, "etl1@example.com", tmp_path, monkeypatch)

    steps = [
        {"type": "standardize_text", "params": {"column": "Region", "case": "lower"}},
        {"type": "drop_duplicate_rows", "params": {}},
    ]
    response = await async_client.post(
        f"/api/v1/etl/datasets/{dataset_id}/preview",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"steps": steps},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["row_count_before"] == 3
    assert body["row_count_after"] == 2  # one duplicate "east" row removed

    # Preview must not have created any new dataset
    datasets = await async_client.get(
        "/api/v1/ingestion/datasets",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
    )
    assert len(datasets.json()) == 1


@pytest.mark.asyncio
async def test_apply_creates_new_dataset_and_preserves_original(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup(async_client, "etl2@example.com", tmp_path, monkeypatch)

    steps = [
        {"type": "standardize_text", "params": {"column": "Region", "case": "lower"}},
        {"type": "drop_duplicate_rows", "params": {}},
    ]
    response = await async_client.post(
        f"/api/v1/etl/datasets/{dataset_id}/apply",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"steps": steps, "new_dataset_name": "Cleaned sales"},
    )
    assert response.status_code == 201
    body = response.json()
    new_dataset_id = body["dataset"]["id"]
    assert body["dataset"]["row_count"] == 2
    assert new_dataset_id != dataset_id

    # Original dataset must be untouched
    original = await async_client.get(
        f"/api/v1/ingestion/datasets/{dataset_id}",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
    )
    assert original.json()["row_count"] == 3

    # Both the original and the new transformed dataset now exist
    datasets = await async_client.get(
        "/api/v1/ingestion/datasets",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
    )
    assert len(datasets.json()) == 2


@pytest.mark.asyncio
async def test_transformation_history_is_recorded(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup(async_client, "etl3@example.com", tmp_path, monkeypatch)

    await async_client.post(
        f"/api/v1/etl/datasets/{dataset_id}/apply",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={
            "steps": [
                {"type": "standardize_text", "params": {"column": "Region", "case": "lower"}},
                {"type": "drop_duplicate_rows", "params": {}},
            ]
        },
    )

    history = await async_client.get(
        f"/api/v1/etl/datasets/{dataset_id}/history",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
    )
    assert history.status_code == 200
    records = history.json()
    assert len(records) == 1
    assert records[0]["row_count_before"] == 3
    assert records[0]["row_count_after"] == 2


@pytest.mark.asyncio
async def test_invalid_step_returns_422_not_500(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup(async_client, "etl4@example.com", tmp_path, monkeypatch)

    response = await async_client.post(
        f"/api/v1/etl/datasets/{dataset_id}/preview",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"steps": [{"type": "rename_columns", "params": {"mapping": {"does_not_exist": "x"}}}]},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_a_step_with_missing_settings_is_a_422_not_a_server_error(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup(async_client, "etl-missing@example.com", tmp_path, monkeypatch)
    r = await async_client.post(
        f"/api/v1/etl/datasets/{dataset_id}/preview",
        headers={"Authorization": f"Bearer {token}"},
        params={"organization_id": org_id},
        json={"steps": [{"type": "filter_rows", "params": {"column": "revenue"}}]},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == "Step 1 (filter_rows) is missing the 'operator' setting"
