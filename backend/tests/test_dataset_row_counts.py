"""A dataset's row count is the rows every feature works on."""

import pytest

from tests.org_helpers import auth, register

# Acme 10, Acme 10 (a duplicate), an empty row, Globex 25: 4 rows in the file, 2 imported.
RAW = b"client,amount\nAcme,10\nAcme,10\n,\nGlobex,25\n"


async def _upload(client, token, org, raw=RAW):
    r = await client.post(
        "/api/v1/ingestion/upload", headers=auth(token), data={"organization_id": org},
        files={"file": ("clients.csv", raw, "text/csv")},
    )
    assert r.status_code == 201, r.text
    return r.json()["dataset"]


@pytest.mark.asyncio
async def test_flagged_rows_are_left_out_everywhere_but_the_file_and_its_reports(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org = await register(async_client, "rowcount1@example.com")
    params = {"organization_id": org}
    dataset = await _upload(async_client, token, org)
    ds = dataset["id"]
    assert dataset["row_count"] == 2
    # Column stats describe the imported rows: the empty row's blanks aren't counted.
    assert {c["name"]: c["null_count"] for c in dataset["columns"]} == {"client": 0, "amount": 0}

    preview = (await async_client.get(f"/api/v1/ingestion/datasets/{ds}/preview", headers=auth(token), params=params)).json()
    assert preview["total_rows"] == 2 and [r["client"] for r in preview["rows"]] == ["Acme", "Globex"]

    # Before the fix this total was 45: the duplicate Acme row was counted.
    kpi = await async_client.post(f"/api/v1/analytics/datasets/{ds}/kpi", headers=auth(token), params=params, json={"metric_column": "amount"})
    assert kpi.json()["total"] == 35

    etl = await async_client.post(
        f"/api/v1/etl/datasets/{ds}/preview", headers=auth(token), params=params,
        json={"steps": [{"type": "standardize_text", "params": {"column": "client", "case": "upper"}}]},
    )
    assert etl.json()["row_count_before"] == 2 and etl.json()["row_count_after"] == 2

    # The quality profile is about the uploaded file, so it still sees and scores the flagged rows.
    profile = (await async_client.get(f"/api/v1/profiling/datasets/{ds}", headers=auth(token), params=params)).json()
    assert profile["row_count"] == 4 and profile["duplicate_row_count"] == 1


@pytest.mark.asyncio
async def test_transform_results_keep_every_row_their_steps_produce(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org = await register(async_client, "rowcount2@example.com")
    params = {"organization_id": org}
    # Distinct in the file; identical once the text is tidied.
    ds = (await _upload(async_client, token, org, raw=b"region,revenue\n East,100\nEAST ,100\nwest,200\n"))["id"]
    applied = await async_client.post(
        f"/api/v1/etl/datasets/{ds}/apply", headers=auth(token), params=params,
        json={"steps": [{"type": "standardize_text", "params": {"column": "region", "case": "lower"}}]},
    )
    assert applied.status_code == 201, applied.text
    result = applied.json()["dataset"]
    assert result["row_count"] == 3
    preview = (await async_client.get(f"/api/v1/ingestion/datasets/{result['id']}/preview", headers=auth(token), params=params)).json()
    assert preview["total_rows"] == 3 and [r["region"] for r in preview["rows"]] == ["east", "east", "west"]
