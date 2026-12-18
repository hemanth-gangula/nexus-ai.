import pandas as pd

from app.reporting.content_builder import build_report_content

COLUMNS = [
    {"name": "region", "inferred_type": "string"},
    {"name": "revenue", "inferred_type": "integer"},
    {"name": "order_date", "inferred_type": "datetime"},
]


def _df():
    return pd.DataFrame(
        {
            "region": ["East", "West", "East", "West"],
            "revenue": [1000, 1000, 400, 900],
            "order_date": ["2026-09-01", "2026-09-01", "2026-10-01", "2026-10-01"],
        }
    )


def test_build_report_content_basic_facts_only():
    content = build_report_content(_df(), COLUMNS, "Sales Data")
    assert content["facts"]["dataset_name"] == "Sales Data"
    assert content["facts"]["row_count"] == 4
    assert content["predictions"] == {}
    assert content["contributors_to_change"] is None


def test_build_report_content_with_kpi_and_contributors():
    content = build_report_content(
        _df(), COLUMNS, "Sales Data", metric_column="revenue", groupby_column="region", date_column="order_date"
    )
    assert content["facts"]["kpi"]["total"] == 3300
    assert content["facts"]["period_comparison"]["trend"] == "decrease"
    assert content["contributors_to_change"][0]["group"] == "East"
    assert any("correlation" in a for a in content["assumptions"])
    assert any("declined" in r for r in content["recommendations"])


def test_build_report_content_with_forecast_declines_gracefully_on_short_history():
    content = build_report_content(
        _df(),
        COLUMNS,
        "Sales Data",
        metric_column="revenue",
        date_column="order_date",
        include_forecast=True,
    )
    assert content["predictions"] == {}
    assert any("Forecast not generated" in limitation for limitation in content["limitations"])


def test_build_report_content_handles_invalid_metric_column_gracefully():
    content = build_report_content(_df(), COLUMNS, "Sales Data", metric_column="does_not_exist")
    assert "kpi_error" in content["facts"]
    assert "kpi" not in content["facts"]


def test_recommendations_always_has_at_least_one_entry():
    clean_df = pd.DataFrame({"a": [1, 2, 3]})
    content = build_report_content(clean_df, [{"name": "a", "inferred_type": "integer"}], "Clean")
    assert len(content["recommendations"]) >= 1
