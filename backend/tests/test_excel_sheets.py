"""Choosing a sheet when importing an Excel workbook, and every later read using it."""

import io

import pandas as pd
import pytest

from app.ingestion.parsers import FileParseError, describe_excel_sheets, resolve_excel_sheet
from tests.org_helpers import add_member, auth, register

XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _workbook() -> bytes:
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        pd.DataFrame({"region": ["East", "West", "North"], "revenue": [100, 200, 300]}).to_excel(
            writer, sheet_name="Sales", index=False
        )
        pd.DataFrame({"supplier": ["Acme", "Globex"], "cost": [40.5, 12.0]}).to_excel(
            writer, sheet_name="Costs", index=False
        )
        pd.DataFrame().to_excel(writer, sheet_name="Notes", index=False)
    return buffer.getvalue()


def test_describe_and_resolve_sheets():
    raw = _workbook()
    assert describe_excel_sheets(raw) == [
        {"name": "Sales", "rows": 3, "columns": 2, "column_names": ["region", "revenue"]},
        {"name": "Costs", "rows": 2, "columns": 2, "column_names": ["supplier", "cost"]},
        {"name": "Notes", "rows": 0, "columns": 0, "column_names": []},
    ]
    assert resolve_excel_sheet(raw, None) == "Sales"
    assert resolve_excel_sheet(raw, "Costs") == "Costs"
    with pytest.raises(FileParseError, match="no sheet called 'Budget'. Its sheets: Sales, Costs, Notes"):
        resolve_excel_sheet(raw, "Budget")


async def _upload(client, token, org, sheet=None, name="book.xlsx", raw=None, mime=XLSX):
    data = {"organization_id": org}
    if sheet is not None:
        data["sheet_name"] = sheet
    return await client.post(
        "/api/v1/ingestion/upload", headers=auth(token), data=data, files={"file": (name, raw or _workbook(), mime)}
    )


@pytest.mark.asyncio
async def test_sheets_endpoint_lists_sheets_and_stores_nothing(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org = await register(async_client, "sheets1@example.com")
    r = await async_client.post(
        "/api/v1/ingestion/sheets", headers=auth(token), data={"organization_id": org},
        files={"file": ("book.xlsx", _workbook(), XLSX)},
    )
    assert r.status_code == 200, r.text
    assert [(s["name"], s["rows"]) for s in r.json()] == [("Sales", 3), ("Costs", 2), ("Notes", 0)]
    datasets = (await async_client.get("/api/v1/ingestion/datasets", headers=auth(token), params={"organization_id": org})).json()
    assert datasets == []

    r = await async_client.post(
        "/api/v1/ingestion/sheets", headers=auth(token), data={"organization_id": org},
        files={"file": ("data.csv", b"a,b\n1,2\n", "text/csv")},
    )
    assert r.status_code == 422 and "Only Excel files" in r.json()["detail"]
    r = await async_client.post(
        "/api/v1/ingestion/sheets", headers=auth(token), data={"organization_id": org},
        files={"file": ("broken.xlsx", b"not a workbook", XLSX)},
    )
    assert r.status_code == 422 and "Could not read Excel file" in r.json()["detail"]

    # Choosing a sheet is part of uploading, so it needs analyst access like the upload.
    viewer = await add_member(async_client, token, org, "sheets1-viewer@example.com", "viewer")
    r = await async_client.post(
        "/api/v1/ingestion/sheets", headers=auth(viewer), data={"organization_id": org},
        files={"file": ("book.xlsx", _workbook(), XLSX)},
    )
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_a_chosen_sheet_is_what_every_later_read_sees(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org = await register(async_client, "sheets2@example.com")
    params = {"organization_id": org}

    r = await _upload(async_client, token, org, sheet="Costs")
    assert r.status_code == 201, r.text
    dataset = r.json()["dataset"]
    assert dataset["sheet_name"] == "Costs" and dataset["row_count"] == 2
    assert [c["name"] for c in dataset["columns"]] == ["supplier", "cost"]
    ds = dataset["id"]

    # Before the fix these read the workbook's first sheet (Sales) instead.
    preview = (await async_client.get(f"/api/v1/ingestion/datasets/{ds}/preview", headers=auth(token), params=params)).json()
    assert preview["columns"] == ["supplier", "cost"]
    profile = await async_client.get(f"/api/v1/profiling/datasets/{ds}", headers=auth(token), params=params)
    assert profile.status_code == 200 and "supplier" in profile.text and "region" not in profile.text
    kpi = await async_client.post(
        f"/api/v1/analytics/datasets/{ds}/kpi", headers=auth(token), params=params, json={"metric_column": "cost"}
    )
    assert kpi.status_code == 200 and kpi.json()["total"] == 52.5
    etl = await async_client.post(
        f"/api/v1/etl/datasets/{ds}/preview", headers=auth(token), params=params,
        json={"steps": [{"type": "filter_rows", "params": {"column": "cost", "operator": "gt", "value": "20"}}]},
    )
    assert etl.status_code == 200 and [row["supplier"] for row in etl.json()["rows"]] == ["Acme"]

    # Without a choice the first sheet is used, and recorded.
    first = (await _upload(async_client, token, org)).json()["dataset"]
    assert first["sheet_name"] == "Sales" and first["row_count"] == 3

    # A sheet that doesn't exist fails the import with a clear message.
    bad = (await _upload(async_client, token, org, sheet="Budget")).json()
    assert bad["dataset"] is None
    assert "no sheet called 'Budget'" in bad["import_record"]["message"]


@pytest.mark.asyncio
async def test_non_utf8_csv_is_readable_after_upload(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org = await register(async_client, "sheets3@example.com")
    raw = "city,amount\nMálaga,10\nZürich,20\nSão Paulo,30\nKöln,40\n".encode("latin-1")
    r = await _upload(async_client, token, org, name="cities.csv", raw=raw, mime="text/csv")
    assert r.status_code == 201 and r.json()["dataset"]["sheet_name"] is None
    ds = r.json()["dataset"]["id"]
    preview = await async_client.get(f"/api/v1/ingestion/datasets/{ds}/preview", headers=auth(token), params={"organization_id": org})
    assert preview.status_code == 200, preview.text
    assert [row["city"] for row in preview.json()["rows"]] == ["Málaga", "Zürich", "São Paulo", "Köln"]
