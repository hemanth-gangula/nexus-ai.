import pandas as pd


class InvalidMetricColumnError(Exception):
    pass


def _coerce_numeric(df: pd.DataFrame, metric_column: str) -> pd.Series:
    if metric_column not in df.columns:
        raise InvalidMetricColumnError(f"Column '{metric_column}' does not exist in this dataset")
    series = pd.to_numeric(df[metric_column], errors="coerce")
    if series.notna().sum() == 0:
        raise InvalidMetricColumnError(f"Column '{metric_column}' has no numeric values to aggregate")
    return series


def compute_kpi(
    df: pd.DataFrame,
    metric_column: str,
    groupby_column: str | None = None,
    date_column: str | None = None,
) -> dict:
    metric = _coerce_numeric(df, metric_column)

    result = {
        "metric_column": metric_column,
        "total": round(float(metric.sum()), 4),
        "mean": round(float(metric.mean()), 4),
        "row_count": int(metric.notna().sum()),
        "breakdown": None,
        "period_comparison": None,
    }

    if groupby_column:
        if groupby_column not in df.columns:
            raise InvalidMetricColumnError(f"Column '{groupby_column}' does not exist in this dataset")
        grouped = (
            pd.DataFrame({groupby_column: df[groupby_column], metric_column: metric})
            .groupby(groupby_column)[metric_column]
            .sum()
            .sort_values(ascending=False)
        )
        result["breakdown"] = {str(k): round(float(v), 4) for k, v in grouped.items()}

    if date_column:
        result["period_comparison"] = _period_over_period(df, metric, date_column)

    return result


def _period_over_period(df: pd.DataFrame, metric: pd.Series, date_column: str) -> dict | None:
    if date_column not in df.columns:
        raise InvalidMetricColumnError(f"Column '{date_column}' does not exist in this dataset")

    dates = pd.to_datetime(df[date_column], errors="coerce")
    valid_mask = dates.notna() & metric.notna()
    if valid_mask.sum() == 0:
        return None

    periods = dates[valid_mask].dt.to_period("M")
    grouped = pd.Series(metric[valid_mask].values, index=periods).groupby(level=0).sum().sort_index()
    if len(grouped) < 2:
        return None

    current_value = float(grouped.iloc[-1])
    previous_value = float(grouped.iloc[-2])
    growth_rate = None if previous_value == 0 else round((current_value - previous_value) / previous_value * 100, 2)
    trend = "increase" if current_value > previous_value else "decrease" if current_value < previous_value else "flat"

    return {
        "current_period": str(grouped.index[-1]),
        "current_value": round(current_value, 4),
        "previous_period": str(grouped.index[-2]),
        "previous_value": round(previous_value, 4),
        "growth_rate_percent": growth_rate,
        "trend": trend,
    }


def period_over_period_contributors(
    df: pd.DataFrame, metric_column: str, groupby_column: str, date_column: str
) -> list[dict]:
    """Breaks a period-over-period change down by group, sorted by the size
    of the decline (most negative delta first) - directly supports the
    spec's example scenario of identifying which products/regions are
    responsible for a revenue decrease. Correlation only, never presented
    as causation - callers must not claim otherwise."""
    metric = _coerce_numeric(df, metric_column)
    if groupby_column not in df.columns:
        raise InvalidMetricColumnError(f"Column '{groupby_column}' does not exist in this dataset")
    if date_column not in df.columns:
        raise InvalidMetricColumnError(f"Column '{date_column}' does not exist in this dataset")

    dates = pd.to_datetime(df[date_column], errors="coerce")
    valid_mask = dates.notna() & metric.notna()
    if valid_mask.sum() == 0:
        return []

    working = pd.DataFrame(
        {
            "group": df[groupby_column][valid_mask],
            "metric": metric[valid_mask],
            "period": dates[valid_mask].dt.to_period("M"),
        }
    )
    pivot = working.groupby(["group", "period"])["metric"].sum().unstack("period").sort_index(axis=1)
    if pivot.shape[1] < 2:
        return []

    current_col, previous_col = pivot.columns[-1], pivot.columns[-2]
    current = pivot[current_col].fillna(0)
    previous = pivot[previous_col].fillna(0)
    delta = current - previous

    contributors = []
    for group in pivot.index:
        prev_val = float(previous[group])
        curr_val = float(current[group])
        pct_change = None if prev_val == 0 else round((curr_val - prev_val) / prev_val * 100, 2)
        contributors.append(
            {
                "group": str(group),
                "previous_value": round(prev_val, 4),
                "current_value": round(curr_val, 4),
                "delta": round(float(delta[group]), 4),
                "pct_change": pct_change,
            }
        )
    return sorted(contributors, key=lambda c: c["delta"])
