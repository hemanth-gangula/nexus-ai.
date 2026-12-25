"""Assembles report content with facts, predictions, assumptions, and
recommendations kept in clearly separate fields throughout - per spec:
'Keep facts, forecasts, assumptions, and recommendations clearly
separated' and 'Never claim correlation proves causation.' This module
only gathers and structures data from already-tested modules (profiling,
analytics, ML) - it never computes a new metric itself."""

from datetime import datetime, timezone

import pandas as pd

from app.analytics.descriptive import correlation_matrix, descriptive_stats
from app.analytics.kpi import InvalidMetricColumnError, compute_kpi, period_over_period_contributors
from app.ml.forecasting import InsufficientDataError, InvalidColumnError, forecast
from app.profiling.profiler import profile_dataset


def build_report_content(
    df: pd.DataFrame,
    columns: list[dict],
    dataset_name: str,
    metric_column: str | None = None,
    groupby_column: str | None = None,
    date_column: str | None = None,
    include_forecast: bool = False,
) -> dict:
    inferred_types = {c["name"]: c["inferred_type"] for c in columns}
    profile = profile_dataset(df, inferred_types)
    stats = descriptive_stats(df)
    correlations = correlation_matrix(df)

    facts: dict = {
        "dataset_name": dataset_name,
        "row_count": profile["row_count"],
        "column_count": profile["column_count"],
        "duplicate_row_count": profile["duplicate_row_count"],
        "data_quality_score": profile["quality_score"]["overall_score"],
        "descriptive_statistics": stats["numeric_columns"],
    }

    kpi_result = None
    contributors = None
    if metric_column:
        try:
            kpi_result = compute_kpi(df, metric_column, groupby_column, date_column)
            facts["kpi"] = {
                "metric_column": metric_column,
                "total": kpi_result["total"],
                "mean": kpi_result["mean"],
                "breakdown": kpi_result["breakdown"],
            }
            if kpi_result.get("period_comparison"):
                facts["period_comparison"] = kpi_result["period_comparison"]
            if groupby_column and date_column:
                contributors = period_over_period_contributors(df, metric_column, groupby_column, date_column)
        except InvalidMetricColumnError as exc:
            facts["kpi_error"] = str(exc)

    predictions: dict = {}
    limitations: list[str] = []
    if include_forecast and metric_column and date_column:
        try:
            forecast_result = forecast(df, date_column, metric_column)
            predictions["forecast"] = forecast_result["forecast"]
            predictions["forecast_evaluation"] = forecast_result["evaluation"]
            if forecast_result.get("warning"):
                limitations.append(forecast_result["warning"])
        except (InsufficientDataError, InvalidColumnError) as exc:
            limitations.append(f"Forecast not generated: {exc}")

    assumptions: list[str] = []
    if contributors:
        assumptions.append(
            "Contributor rankings reflect correlation (which groups moved most alongside the overall "
            "change), not a verified causal analysis - investigate before acting on them as root causes."
        )

    recommendations: list[str] = []
    if facts["data_quality_score"] < 70:
        recommendations.append(
            f"Data quality score is {facts['data_quality_score']}/100 - review the profiling report's "
            "component breakdown before relying heavily on derived metrics."
        )
    if kpi_result and (kpi_result.get("period_comparison") or {}).get("trend") == "decrease":
        recommendations.append(
            "The tracked metric declined period-over-period - review the top contributors below before "
            "taking action, since they show correlation, not confirmed cause."
        )
    if not recommendations:
        recommendations.append("No automated recommendations triggered by the current thresholds.")

    return {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "dataset_name": dataset_name,
        "facts": facts,
        "contributors_to_change": contributors,
        "predictions": predictions,
        "assumptions": assumptions,
        "limitations": limitations,
        "recommendations": recommendations,
    }
