import pandas as pd
import pytest

from app.analytics.kpi import InvalidMetricColumnError, compute_kpi, period_over_period_contributors


def test_compute_kpi_totals_and_mean():
    df = pd.DataFrame({"revenue": [100, 200, 300]})
    result = compute_kpi(df, "revenue")
    assert result["total"] == 600.0
    assert result["mean"] == 200.0
    assert result["breakdown"] is None


def test_compute_kpi_breakdown_by_group_sorted_descending():
    df = pd.DataFrame({"revenue": [100, 50, 300], "region": ["East", "West", "East"]})
    result = compute_kpi(df, "revenue", groupby_column="region")
    assert result["breakdown"] == {"East": 400.0, "West": 50.0}
    assert list(result["breakdown"].keys())[0] == "East"  # sorted descending


def test_compute_kpi_rejects_nonexistent_column():
    df = pd.DataFrame({"revenue": [1, 2, 3]})
    with pytest.raises(InvalidMetricColumnError):
        compute_kpi(df, "does_not_exist")


def test_compute_kpi_period_over_period_detects_decline():
    df = pd.DataFrame(
        {
            "revenue": [1000, 1000, 400, 400],
            "order_date": ["2026-09-01", "2026-09-15", "2026-10-01", "2026-10-15"],
        }
    )
    result = compute_kpi(df, "revenue", date_column="order_date")
    comparison = result["period_comparison"]
    assert comparison["previous_value"] == 2000.0
    assert comparison["current_value"] == 800.0
    assert comparison["trend"] == "decrease"
    assert comparison["growth_rate_percent"] == -60.0


def test_period_over_period_contributors_identifies_biggest_decliner():
    df = pd.DataFrame(
        {
            "revenue": [1000, 1000, 100, 900],
            "region": ["East", "West", "East", "West"],
            "order_date": ["2026-09-01", "2026-09-01", "2026-10-01", "2026-10-01"],
        }
    )
    contributors = period_over_period_contributors(df, "revenue", "region", "order_date")
    assert contributors[0]["group"] == "East"
    assert contributors[0]["delta"] == -900.0
    assert contributors[-1]["group"] == "West"
