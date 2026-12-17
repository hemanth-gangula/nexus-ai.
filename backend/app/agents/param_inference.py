def infer_default_kpi_params(columns: list[dict]) -> dict:
    """Picks reasonable default metric/groupby/date columns for the
    Business Analyst and Forecasting agents when the question doesn't
    explicitly name columns - a free-text question like 'how are we
    doing?' has no SQL-shaped parameters to extract, so the agents need
    some default to operate on."""
    metric_column = next((c["name"] for c in columns if c["inferred_type"] in ("integer", "float")), None)
    groupby_column = next((c["name"] for c in columns if c["inferred_type"] == "string"), None)
    date_column = next((c["name"] for c in columns if c["inferred_type"] == "datetime"), None)
    return {"metric_column": metric_column, "groupby_column": groupby_column, "date_column": date_column}
