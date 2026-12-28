"""The downloadable import problems report."""

import csv
import io

import pandas as pd
import pytest

from app.ingestion.problem_report import build_problem_csv, summarize_problems
from tests.org_helpers import add_member, auth, register

# Row 3 repeats row 2, row 4 is empty, and one cell would run as a formula in Excel.
RAW = b"name,amount\nAcme,10\nAcme,10\n,\n=HYPERLINK(\"http://x\"),5\nZurich,-3\n"


def _rows(text: str) -> list[list[str]]:
    return list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))


async def _upload(client, token, org, raw=RAW, name="clients.csv"):
    r = await client.post(
        "/api/v1/ingestion/upload", headers=auth(token), data={"organization_id": org},
        files={"file": (name, raw, "text/csv")},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_report_rows_use_file_row_numbers_and_neutralise_formulas():
    df = pd.DataFrame({"name": ["Acme", "Acme", "=SUM(A1)"], "amount": [10, 10, -3]})
    report = [
        {"row_index": 1, "column": None, "message": "Duplicate of an earlier row"},
        {"row_index": 2, "column": "name", "message": "Looks odd"},
        {"row_index": -1, "column": None, "message": "Duplicate column names: ['x']"},
    ]
    rows = _rows(build_problem_csv(report, df))
    assert rows[0] == ["Row in file", "Column", "Problem", "name", "amount"]
    assert rows[1] == ["3", "", "Duplicate of an earlier row", "Acme", "10"]
    # Text formulas get an apostrophe; negative numbers stay numbers.
    assert rows[2] == ["4", "name", "Looks odd", "'=SUM(A1)", "-3"]
    assert rows[3] == ["", "", "Duplicate column names: ['x']"]
    assert summarize_problems(report) == {"duplicate": 1, "empty": 0, "other": 2}


@pytest.mark.asyncio
async def test_download_lists_flagged_rows_with_their_values(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org = await register(async_client, "problems1@example.com")
    result = await _upload(async_client, token, org)
    record = result["import_record"]
    assert record["problem_counts"] == {"duplicate": 1, "empty": 1, "other": 0}
    assert "error_report" not in record

    history = (await async_client.get("/api/v1/ingestion/history", headers=auth(token), params={"organization_id": org})).json()
    assert history[0]["problem_counts"] == {"duplicate": 1, "empty": 1, "other": 0}

    # Viewers can download it, like they can read the history.
    viewer = await add_member(async_client, token, org, "problems1-viewer@example.com", "viewer")
    r = await async_client.get(
        f"/api/v1/ingestion/history/{record['id']}/problems", headers=auth(viewer), params={"organization_id": org}
    )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert r.headers["content-disposition"] == 'attachment; filename="clients-problems.csv"'
    assert r.text.startswith("\ufeff")
    assert _rows(r.text) == [
        ["Row in file", "Column", "Problem", "name", "amount"],
        ["3", "", "Duplicate of an earlier row", "Acme", "10.0"],
        ["4", "", "Row is entirely empty", "", ""],
    ]


@pytest.mark.asyncio
async def test_failed_imports_and_other_organizations(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org = await register(async_client, "problems2@example.com")
    failed = await _upload(async_client, token, org, raw=b"not,a\nworkbook", name="broken.xlsx")
    assert failed["dataset"] is None and failed["import_record"]["problem_counts"]["other"] == 1
    r = await async_client.get(
        f"/api/v1/ingestion/history/{failed['import_record']['id']}/problems", headers=auth(token),
        params={"organization_id": org},
    )
    rows = _rows(r.text)
    assert rows[0] == ["Row in file", "Column", "Problem"] and rows[1][0] == "" and "isn't an Excel workbook" in rows[1][2]

    # Another organization's import is a 404, not a leak.
    other_token, other_org = await register(async_client, "problems3@example.com", "Other Corp")
    r = await async_client.get(
        f"/api/v1/ingestion/history/{failed['import_record']['id']}/problems", headers=auth(other_token),
        params={"organization_id": other_org},
    )
    assert r.status_code == 404
