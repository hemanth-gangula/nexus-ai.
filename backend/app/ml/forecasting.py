"""Time-series forecasting. Per spec: prevent data leakage via correct
train/eval splits, clearly distinguish observations from predictions, and
never produce a misleading forecast when the data is insufficient."""

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression

MIN_PERIODS_REQUIRED = 4


class InsufficientDataError(Exception):
    pass


class InvalidColumnError(Exception):
    pass


def _aggregate_by_period(df: pd.DataFrame, date_column: str, metric_column: str) -> pd.Series:
    if date_column not in df.columns:
        raise InvalidColumnError(f"Column '{date_column}' does not exist in this dataset")
    if metric_column not in df.columns:
        raise InvalidColumnError(f"Column '{metric_column}' does not exist in this dataset")

    dates = pd.to_datetime(df[date_column], errors="coerce")
    metric = pd.to_numeric(df[metric_column], errors="coerce")
    valid = dates.notna() & metric.notna()
    if valid.sum() == 0:
        raise InvalidColumnError("No rows have both a valid date and a valid numeric metric value")

    periods = dates[valid].dt.to_period("M")
    return pd.Series(metric[valid].values, index=periods).groupby(level=0).sum().sort_index()


def _fit_and_predict(x: np.ndarray, y: np.ndarray, predict_x: np.ndarray) -> np.ndarray:
    model = LinearRegression()
    model.fit(x.reshape(-1, 1), y)
    return model.predict(predict_x.reshape(-1, 1))


def forecast(df: pd.DataFrame, date_column: str, metric_column: str, periods_ahead: int = 3) -> dict:
    series = _aggregate_by_period(df, date_column, metric_column)
    if len(series) < MIN_PERIODS_REQUIRED:
        raise InsufficientDataError(
            f"Need at least {MIN_PERIODS_REQUIRED} historical periods to forecast responsibly; "
            f"this dataset only has {len(series)}. Refusing to produce a misleading forecast."
        )

    x_all = np.arange(len(series))
    y_all = series.to_numpy(dtype=float)

    # Backtest: fit on all-but-the-last period, evaluate against the real
    # held-out last period, before ever touching the future - this is the
    # train/eval split the spec requires, not just a vibe-check.
    backtest_pred = _fit_and_predict(x_all[:-1], y_all[:-1], x_all[-1:])[0]
    actual_last = y_all[-1]
    backtest_mae = abs(backtest_pred - actual_last)
    backtest_mape = None if actual_last == 0 else round(abs(backtest_pred - actual_last) / abs(actual_last) * 100, 2)

    # Only now, having evaluated honestly, refit on the full history to
    # produce the actual future forecast.
    future_x = np.arange(len(series), len(series) + periods_ahead)
    residual_std = float(np.std(y_all - _fit_and_predict(x_all, y_all, x_all))) if len(y_all) > 2 else 0.0
    future_pred = _fit_and_predict(x_all, y_all, future_x)

    history = [{"period": str(p), "value": round(float(v), 4), "kind": "observed"} for p, v in series.items()]
    future_periods = pd.period_range(series.index[-1] + 1, periods=periods_ahead, freq="M")
    forecast_points = [
        {
            "period": str(p),
            "value": round(float(v), 4),
            "kind": "forecast",
            "lower_bound": round(float(v - 1.96 * residual_std), 4),
            "upper_bound": round(float(v + 1.96 * residual_std), 4),
        }
        for p, v in zip(future_periods, future_pred)
    ]

    return {
        "history": history,
        "forecast": forecast_points,
        "evaluation": {
            "method": "backtest on the most recent held-out period (never seen during fitting)",
            "backtest_mae": round(float(backtest_mae), 4),
            "backtest_mape_percent": backtest_mape,
        },
        "model": "linear trend (ordinary least squares)",
        "warning": (
            None
            if len(series) >= 6
            else "Forecast is based on a short history (<6 periods) - treat with low confidence."
        ),
    }
