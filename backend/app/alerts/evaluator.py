import pandas as pd

from app.analytics.kpi import InvalidMetricColumnError, compute_kpi
from app.ml.anomaly_detection import InsufficientDataError, InvalidColumnError, detect_anomalies


class AlertEvaluationError(Exception):
    """Raised when a rule can't be evaluated at all (e.g. a configured
    column no longer exists on the dataset) - distinct from "evaluated
    successfully and didn't trigger". Callers must surface this as an
    error, never silently treat it as "no alert"."""


_CONDITIONS = {
    "gt": lambda observed, threshold: observed > threshold,
    "gte": lambda observed, threshold: observed >= threshold,
    "lt": lambda observed, threshold: observed < threshold,
    "lte": lambda observed, threshold: observed <= threshold,
    "eq": lambda observed, threshold: observed == threshold,
}

_CONDITION_LABELS = {
    "gt": "greater than",
    "gte": "greater than or equal to",
    "lt": "less than",
    "lte": "less than or equal to",
    "eq": "equal to",
}


def evaluate_threshold_rule(
    df: pd.DataFrame,
    metric_column: str,
    aggregation: str,
    condition: str,
    threshold_value: float,
) -> dict:
    """Reuses app.analytics.kpi.compute_kpi - the same aggregation logic
    already tested and used by the Analytics & BI module - rather than
    re-implementing sum/mean here."""
    try:
        kpi = compute_kpi(df, metric_column)
    except InvalidMetricColumnError as exc:
        raise AlertEvaluationError(str(exc)) from exc

    observed_value = kpi["total"] if aggregation == "sum" else kpi["mean"]
    triggered = bool(_CONDITIONS[condition](observed_value, threshold_value))

    message = (
        f"{metric_column} ({aggregation}) is {observed_value} - "
        f"{'breaches' if triggered else 'within bounds of'} "
        f"'{_CONDITION_LABELS[condition]} {threshold_value}'"
    )

    return {
        "triggered": triggered,
        "observed_value": round(float(observed_value), 4),
        "message": message,
        "details": {"aggregation": aggregation, "condition": condition, "threshold_value": threshold_value},
    }


def evaluate_anomaly_rule(df: pd.DataFrame, columns: list[str], contamination: float = 0.05) -> dict:
    """Reuses app.ml.anomaly_detection.detect_anomalies (Local Outlier
    Factor) - the same tested anomaly-detection module used standalone in
    Module 5. A rule "triggers" when at least one anomaly is found in the
    dataset's current data."""
    try:
        result = detect_anomalies(df, columns, contamination=contamination)
    except (InsufficientDataError, InvalidColumnError) as exc:
        raise AlertEvaluationError(str(exc)) from exc

    triggered = result["anomaly_count"] > 0
    worst = result["anomalies"][0] if result["anomalies"] else None

    message = (
        f"Detected {result['anomaly_count']} anomalous row(s) across {columns}"
        if triggered
        else f"No anomalies detected across {columns} ({result['rows_evaluated']} rows evaluated)"
    )

    return {
        "triggered": triggered,
        "observed_value": float(result["anomaly_count"]),
        "message": message,
        "details": {
            "anomaly_count": result["anomaly_count"],
            "rows_evaluated": result["rows_evaluated"],
            "worst_anomaly": worst,
            "columns_used": columns,
        },
    }
