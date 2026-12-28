"""Warning before the same file is uploaded again: the file's SHA-256 is kept
with its dataset, checked before uploading, and reported after uploading."""

import hashlib
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select

from app.models.dataset import Dataset
from tests.org_helpers import add_member, auth, register

CSV = b"region,revenue\nEast,10\nWest,20\nNorth,5\n"
WORKBOOK = (Path(__file__).parent / "fixtures" / "legacy-workbook.xls").read_bytes()


@pytest.fixture(autouse=True)
def _uploads(monkeypatch, tmp_path):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))


async def _upload(client, token, org, content=CSV, name="sales.csv", sheet=None):
    data = {"organization_id": org}
    if sheet:
        data["sheet_name"] = sheet
    r = await client.post("/api/v1/ingestion/upload", headers=auth(token), data=data, files={"file": (name, content)})
    assert r.status_code == 201, r.text
    return r.json()


async def _check(client, token, org, content=CSV, sheet=None, size=True):
    body = {"organization_id": org, "sha256": hashlib.sha256(content).hexdigest(), "sheet_name": sheet}
    if size:
        body["size"] = len(content)
    return await client.post("/api/v1/ingestion/duplicates", headers=auth(token), json=body)


async def test_the_same_file_is_found_before_and_after_uploading(async_client):
    token, org = await register(async_client, "dup-ana@example.com")
    first = await _upload(async_client, token, org)
    assert first["duplicates"] == []

    r = await _check(async_client, token, org)
    assert r.status_code == 200, r.text
    [match] = r.json()
    assert match["id"] == first["dataset"]["id"] and match["name"] == "sales.csv"
    assert match["row_count"] == 3 and match["uploaded_by"] == "dup-ana" and match["sheet_name"] is None

    # Uploading anyway works, and the result names the earlier one.
    second = await _upload(async_client, token, org, name="sales-again.csv")
    assert [d["id"] for d in second["duplicates"]] == [first["dataset"]["id"]]
    # Both are found (newest first on PostgreSQL; SQLite's timestamps here share a second).
    assert sorted(d["name"] for d in (await _check(async_client, token, org)).json()) == ["sales-again.csv", "sales.csv"]

    # Different content, even with the same name, isn't a duplicate.
    other = CSV + b"South,1\n"
    assert (await _check(async_client, token, org, content=other)).json() == []
    assert (await _upload(async_client, token, org, content=other))["duplicates"] == []


async def test_a_workbook_is_a_duplicate_only_for_the_same_sheet(async_client):
    token, org = await register(async_client, "dup-sheets@example.com")
    sales = await _upload(async_client, token, org, content=WORKBOOK, name="legacy.xls", sheet="Sales")
    assert (await _check(async_client, token, org, content=WORKBOOK, sheet="Costs")).json() == []
    [match] = (await _check(async_client, token, org, content=WORKBOOK, sheet="Sales")).json()
    assert match["id"] == sales["dataset"]["id"] and match["sheet_name"] == "Sales"
    costs = await _upload(async_client, token, org, content=WORKBOOK, name="legacy.xls", sheet="Costs")
    assert costs["duplicates"] == []


async def test_older_uploads_without_a_fingerprint_are_found_by_size(async_client, db_session):
    token, org = await register(async_client, "dup-old@example.com")
    first = await _upload(async_client, token, org)
    dataset = (await db_session.execute(select(Dataset).where(Dataset.id == uuid.UUID(first["dataset"]["id"])))).scalar_one()
    dataset.content_sha256 = None  # as uploaded before fingerprints existed
    await db_session.commit()

    # Without the size nothing can be compared; with it the stored file is fingerprinted.
    assert (await _check(async_client, token, org, size=False)).json() == []
    assert len((await _check(async_client, token, org)).json()) == 1
    await db_session.refresh(dataset)
    assert dataset.content_sha256 == hashlib.sha256(CSV).hexdigest()


async def test_transform_results_and_deleted_datasets_are_not_duplicates(async_client, db_session):
    token, org = await register(async_client, "dup-derived@example.com")
    first = await _upload(async_client, token, org)
    second = await _upload(async_client, token, org)
    derived = (await db_session.execute(select(Dataset).where(Dataset.id == uuid.UUID(second["dataset"]["id"])))).scalar_one()
    derived.parent_dataset_id = uuid.UUID(first["dataset"]["id"])
    await db_session.commit()
    assert [d["id"] for d in (await _check(async_client, token, org)).json()] == [first["dataset"]["id"]]

    derived.parent_dataset_id = None
    await db_session.commit()
    r = await async_client.delete(f"/api/v1/ingestion/datasets/{first['dataset']['id']}", headers=auth(token),
                                  params={"organization_id": org})
    assert r.status_code == 204, r.text
    assert [d["id"] for d in (await _check(async_client, token, org)).json()] == [second["dataset"]["id"]]


async def test_checks_stay_inside_the_organization_and_need_the_upload_role(async_client):
    owner, org = await register(async_client, "dup-owner@example.com")
    await _upload(async_client, owner, org)
    other, other_org = await register(async_client, "dup-other@example.com", "Other Co")
    assert (await _check(async_client, other, other_org)).json() == []
    assert (await _check(async_client, other, org)).status_code == 403

    viewer = await add_member(async_client, owner, org, "dup-viewer@example.com", "viewer")
    assert (await _check(async_client, viewer, org)).status_code == 403

    bad = await async_client.post("/api/v1/ingestion/duplicates", headers=auth(owner),
                                  json={"organization_id": org, "sha256": "not-a-hash"})
    assert bad.status_code == 422
