import csv
import io
import json

import openpyxl
import pytest
from pypdf import PdfReader

from app.reporting.csv_renderer import render_csv
from app.reporting.excel_renderer import render_excel
from app.reporting.json_renderer import render_json
from app.reporting.pdf_renderer import render_pdf


@pytest.fixture()
def content():
    return {
        "generated_at": "2026-12-18T00:00:00+00:00",
        "dataset_name": "Sales Data",
        "facts": {
            "dataset_name": "Sales Data",
            "row_count": 4,
            "column_count": 3,
            "data_quality_score": 85.0,
            "kpi": {"metric_column": "revenue", "total": 3300, "mean": 825.0, "breakdown": {"East": 1400, "West": 1900}},
        },
        "contributors_to_change": [
            {"group": "East", "previous_value": 1000.0, "current_value": 400.0, "delta": -600.0, "pct_change": -60.0}
        ],
        "predictions": {"forecast": [{"period": "2026-11", "value": 123.4, "kind": "forecast"}]},
        "assumptions": ["Contributor rankings reflect correlation, not confirmed causation."],
        "limitations": ["Forecast based on a short history."],
        "recommendations": ["Review data quality before relying on derived metrics."],
    }


def test_render_json_produces_valid_round_trippable_json(content):
    raw = render_json(content)
    parsed = json.loads(raw)
    assert parsed["dataset_name"] == "Sales Data"
    assert parsed["facts"]["kpi"]["total"] == 3300


def test_render_csv_produces_valid_parseable_csv(content):
    raw = render_csv(content)
    reader = csv.reader(io.StringIO(raw.decode("utf-8")))
    rows = list(reader)
    assert rows[0] == ["section", "key", "value"]
    sections = {row[0] for row in rows[1:]}
    assert sections == {"facts", "limitations", "assumptions", "recommendations"}


def test_render_excel_produces_a_valid_readable_workbook(content):
    raw = render_excel(content)
    workbook = openpyxl.load_workbook(io.BytesIO(raw))
    assert "Summary" in workbook.sheetnames
    assert "Facts" in workbook.sheetnames
    assert "KPI Breakdown" in workbook.sheetnames
    assert "Contributors" in workbook.sheetnames
    facts_sheet = workbook["Facts"]
    assert facts_sheet["A1"].value == "Key"


def test_render_pdf_produces_a_valid_readable_pdf_with_real_content(content):
    raw = render_pdf(content)
    assert raw.startswith(b"%PDF")
    reader = PdfReader(io.BytesIO(raw))
    assert len(reader.pages) >= 1
    full_text = "\n".join(page.extract_text() or "" for page in reader.pages)
    assert "Sales Data" in full_text
    assert "Facts" in full_text
    assert "correlation" in full_text.lower() or "Contributors" in full_text


def test_render_excel_handles_report_with_no_kpi_or_contributors():
    minimal_content = {
        "generated_at": "2026-12-18T00:00:00+00:00",
        "dataset_name": "Empty Report",
        "facts": {"row_count": 0},
        "contributors_to_change": None,
        "predictions": {},
        "assumptions": [],
        "limitations": [],
        "recommendations": ["No automated recommendations triggered."],
    }
    raw = render_excel(minimal_content)
    workbook = openpyxl.load_workbook(io.BytesIO(raw))
    assert "KPI Breakdown" not in workbook.sheetnames
    assert "Contributors" not in workbook.sheetnames
