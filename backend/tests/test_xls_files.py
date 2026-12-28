"""Old-format Excel files (.xls, read with xlrd), and files whose Excel name doesn't match their content."""

from pathlib import Path

import pytest

from app.ingestion.parsers import FileParseError, describe_excel_sheets, parse_excel
from tests.org_helpers import auth, register
from tests.test_excel_sheets import XLSX, _workbook

XLS = "application/vnd.ms-excel"
# Two sheets: Sales (region, revenue, order_date: 3 rows) and Costs (supplier, amount: 2 rows).
LEGACY = (Path(__file__).parent / "fixtures" / "legacy-workbook.xls").read_bytes()


def test_xls_sheets_and_values_are_read():
    assert describe_excel_sheets(LEGACY) == [
        {"name": "Sales", "rows": 3, "columns": 3, "column_names": ["region", "revenue", "order_date"]},
        {"name": "Costs", "rows": 2, "columns": 2, "column_names": ["supplier", "amount"]},
    ]
    df = parse_excel(LEGACY, "Sales")
    assert df["region"].tolist() == ["East", "West", "South"]
    assert df["revenue"].tolist() == [1200, 950, 700]
    # Dates are stored as numbers in .xls; they must come back as dates.
    assert str(df["order_date"].dtype).startswith("datetime64")
    assert df["order_date"].dt.strftime("%Y-%m-%d").tolist() == ["2024-01-05", "2024-01-06", "2024-01-07"]


def test_a_file_that_isnt_a_workbook_gets_a_clear_message():
    for fake in (b"region,revenue\nEast,1\n", b"<html><table><tr><td>a</td></tr></table></html>"):
        with pytest.raises(FileParseError, match="isn't an Excel workbook"):
            parse_excel(fake)


async def _upload(client, token, org, name, raw, mime, sheet=None):
    data = {"organization_id": org}
    if sheet is not None:
        data["sheet_name"] = sheet
    return await client.post("/api/v1/ingestion/upload", headers=auth(token), data=data, files={"file": (name, raw, mime)})


@pytest.mark.asyncio
async def test_xls_upload_is_listed_imported_and_read_back(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org = await register(async_client, "xls1@example.com")
    params = {"organization_id": org}

    sheets = await async_client.post(
        "/api/v1/ingestion/sheets", headers=auth(token), data=params, files={"file": ("legacy.xls", LEGACY, XLS)}
    )
    assert sheets.status_code == 200, sheets.text
    assert [(s["name"], s["rows"]) for s in sheets.json()] == [("Sales", 3), ("Costs", 2)]

    r = await _upload(async_client, token, org, "legacy.xls", LEGACY, XLS, sheet="Costs")
    assert r.status_code == 201, r.text
    dataset = r.json()["dataset"]
    assert dataset["source_type"] == "excel" and dataset["sheet_name"] == "Costs" and dataset["row_count"] == 2
    assert [c["name"] for c in dataset["columns"]] == ["supplier", "amount"]
    ds = dataset["id"]

    # Later reads open the stored .xls again, from the chosen sheet.
    preview = (await async_client.get(f"/api/v1/ingestion/datasets/{ds}/preview", headers=auth(token), params=params)).json()
    assert [row["supplier"] for row in preview["rows"]] == ["Acme", "Globex"]
    kpi = await async_client.post(
        f"/api/v1/analytics/datasets/{ds}/kpi", headers=auth(token), params=params, json={"metric_column": "amount"}
    )
    assert kpi.status_code == 200 and kpi.json()["total"] == 750

    sales = (await _upload(async_client, token, org, "legacy.xls", LEGACY, XLS)).json()["dataset"]
    assert sales["sheet_name"] == "Sales"
    types = {c["name"]: c["inferred_type"] for c in sales["columns"]}
    assert types["order_date"] == "datetime" and types["revenue"] in ("integer", "float")
    profile = await async_client.get(f"/api/v1/profiling/datasets/{sales['id']}", headers=auth(token), params=params)
    assert profile.status_code == 200 and "order_date" in profile.text


@pytest.mark.asyncio
async def test_excel_name_that_doesnt_match_the_content(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org = await register(async_client, "xls2@example.com")
    params = {"organization_id": org}

    # A new-format workbook saved with an old .xls name is read by its content.
    renamed = await _upload(async_client, token, org, "renamed.xls", _workbook(), XLS, sheet="Costs")
    assert renamed.status_code == 201, renamed.text
    ds = renamed.json()["dataset"]["id"]
    preview = (await async_client.get(f"/api/v1/ingestion/datasets/{ds}/preview", headers=auth(token), params=params)).json()
    assert preview["columns"] == ["supplier", "cost"]

    # A CSV exported with an Excel name fails with a message saying what to do.
    fake = (await _upload(async_client, token, org, "export.xls", b"region,revenue\nEast,1\n", XLS)).json()
    assert fake["dataset"] is None
    assert "isn't an Excel workbook" in fake["import_record"]["message"]
    assert "save it as .xlsx or CSV" in fake["import_record"]["message"]
    r = await async_client.post(
        "/api/v1/ingestion/sheets", headers=auth(token), data=params, files={"file": ("export.xlsx", b"a,b\n1,2\n", XLSX)}
    )
    assert r.status_code == 422 and "isn't an Excel workbook" in r.json()["detail"]
