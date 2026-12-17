import pandas as pd
import pytest

from app.ml.forecasting import InsufficientDataError, InvalidColumnError, forecast


def _trend_df(n_periods=6):
    rows = []
    for i in range(n_periods):
        rows.append({"order_date": f"2026-{i + 1:02d}-01", "revenue": 1000 + i * 200})
    return pd.DataFrame(rows)


def test_forecast_distinguishes_observed_from_forecast():
    df = _trend_df()
    result = forecast(df, "order_date", "revenue", periods_ahead=2)
    assert all(p["kind"] == "observed" for p in result["history"])
    assert all(p["kind"] == "forecast" for p in result["forecast"])
    assert len(result["forecast"]) == 2


def test_forecast_follows_a_clear_upward_trend():
    df = _trend_df()
    result = forecast(df, "order_date", "revenue", periods_ahead=1)
    last_observed = result["history"][-1]["value"]
    first_forecast = result["forecast"][0]["value"]
    assert first_forecast > last_observed


def test_forecast_includes_honest_backtest_evaluation():
    df = _trend_df()
    result = forecast(df, "order_date", "revenue")
    assert "backtest_mae" in result["evaluation"]
    assert result["evaluation"]["backtest_mae"] >= 0


def test_forecast_refuses_on_insufficient_data():
    df = _trend_df(n_periods=2)
    with pytest.raises(InsufficientDataError):
        forecast(df, "order_date", "revenue")


def test_forecast_rejects_invalid_column():
    df = _trend_df()
    with pytest.raises(InvalidColumnError):
        forecast(df, "does_not_exist", "revenue")


def test_forecast_warns_on_short_history():
    df = _trend_df(n_periods=4)
    result = forecast(df, "order_date", "revenue")
    assert result["warning"] is not None


def test_forecast_no_warning_with_enough_history():
    df = _trend_df(n_periods=8)
    result = forecast(df, "order_date", "revenue")
    assert result["warning"] is None
