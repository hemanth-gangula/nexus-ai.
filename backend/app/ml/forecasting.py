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


MOVING_AVERAGE_WINDOW = 3

# The forecasting methods available. Linear trend is the default; the other
# two are simple baselines - a trend model is only worth using if it beats them.
METHODS: dict[str, str] = {
    "linear_trend": "linear trend (ordinary least squares)",
    "naive": "naive (repeats the last observed value)",
    "moving_average": f"moving average (mean of the last {MOVING_AVERAGE_WINDOW} periods)",
}


def _predict(method: str, y_train: np.ndarray, steps: int) -> np.ndarray:
    """Predicts the `steps` periods after `y_train`, using only `y_train`."""
    if method == "linear_trend":
        x = np.arange(len(y_train))
        return _fit_and_predict(x, y_train, np.arange(len(y_train), len(y_train) + steps))
    if method == "naive":
        return np.full(steps, y_train[-1])
    if method == "moving_average":
        return np.full(steps, y_train[-MOVING_AVERAGE_WINDOW:].mean())
    raise ValueError(f"Unknown forecasting method '{method}'. Choose one of: {', '.join(METHODS)}.")


def _rolling_backtest(method: str, y: np.ndarray) -> dict:
    """One-step-ahead forecasts for each of the last few periods, each made
    only from the periods before it. Same periods for every method, so
    their errors can be compared fairly."""
    holdout = min(3, len(y) - (MIN_PERIODS_REQUIRED - 1))
    errors, percent_errors, points = [], [], []
    for t in range(len(y) - holdout, len(y)):
        predicted = float(_predict(method, y[:t], 1)[0])
        error = abs(predicted - y[t])
        errors.append(error)
        if y[t] != 0:
            percent_errors.append(error / abs(y[t]) * 100)
        points.append({"index": t, "predicted": round(predicted, 4), "actual": round(float(y[t]), 4)})
    return {
        "periods": holdout,
        "mae": round(float(np.mean(errors)), 4),
        "mape_percent": round(float(np.mean(percent_errors)), 2) if percent_errors else None,
        "points": points,
    }


def forecast(
    df: pd.DataFrame, date_column: str, metric_column: str, periods_ahead: int = 3, method: str = "linear_trend"
) -> dict:
    if method not in METHODS:
        raise InvalidColumnError(f"Unknown forecasting method '{method}'. Choose one of: {', '.join(METHODS)}.")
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
    backtest_pred = _predict(method, y_all[:-1], 1)[0]
    actual_last = y_all[-1]
    backtest_mae = abs(backtest_pred - actual_last)
    backtest_mape = None if actual_last == 0 else round(abs(backtest_pred - actual_last) / abs(actual_last) * 100, 2)
    rolling = _rolling_backtest(method, y_all)
    periods = [str(p) for p in series.index]
    for point in rolling["points"]:
        point["period"] = periods[point.pop("index")]

    # Only now, having evaluated honestly, refit on the full history to
    # produce the actual future forecast.
    if method == "linear_trend":
        residual_std = float(np.std(y_all - _fit_and_predict(x_all, y_all, x_all))) if len(y_all) > 2 else 0.0
    else:
        # Baselines have no fitted line: use their own one-step errors.
        one_step = [y_all[t] - _predict(method, y_all[:t], 1)[0] for t in range(1, len(y_all))]
        residual_std = float(np.std(one_step)) if len(one_step) > 1 else 0.0
    future_pred = _predict(method, y_all, periods_ahead)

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
            "rolling_periods": rolling["periods"],
            "rolling_mae": rolling["mae"],
            "rolling_mape_percent": rolling["mape_percent"],
            "rolling_points": rolling["points"],
        },
        "model": METHODS[method],
        "method": method,
        "warning": (
            None
            if len(series) >= 6
            else "Forecast is based on a short history (<6 periods) - treat with low confidence."
        ),
    }


def compare_methods(df: pd.DataFrame, date_column: str, metric_column: str) -> dict:
    """Scores every method on the same held-out periods (one step ahead,
    each made only from earlier periods). Lower error is better."""
    results = []
    for method in METHODS:
        evaluation = forecast(df, date_column, metric_column, 1, method)["evaluation"]
        results.append(
            {
                "method": method,
                "model": METHODS[method],
                "mae": evaluation["rolling_mae"],
                "mape_percent": evaluation["rolling_mape_percent"],
                "periods": evaluation["rolling_periods"],
            }
        )
    best = min(results, key=lambda r: r["mae"])
    held_out = results[0]["periods"]
    return {
        "metric_column": metric_column,
        "date_column": date_column,
        "methods": results,
        "best_method": best["method"],
        "explanation": (
            f"Each method forecast the last {held_out} period{'s' if held_out != 1 else ''} one at a time, "
            "using only the periods before. MAE is the average miss in the metric's units; lower is better. "
            + ("Few periods were held out, so treat the ranking as rough." if held_out < 3 else "")
        ).strip(),
    }

