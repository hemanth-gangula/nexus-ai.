from app.agents.param_inference import infer_default_kpi_params


def test_picks_first_numeric_string_and_datetime_columns():
    columns = [
        {"name": "region", "inferred_type": "string"},
        {"name": "order_date", "inferred_type": "datetime"},
        {"name": "revenue", "inferred_type": "float"},
        {"name": "units", "inferred_type": "integer"},
    ]
    result = infer_default_kpi_params(columns)
    assert result == {"metric_column": "revenue", "groupby_column": "region", "date_column": "order_date"}


def test_returns_none_for_missing_categories():
    columns = [{"name": "id", "inferred_type": "integer"}]
    result = infer_default_kpi_params(columns)
    assert result["metric_column"] == "id"
    assert result["groupby_column"] is None
    assert result["date_column"] is None


def test_handles_empty_columns():
    assert infer_default_kpi_params([]) == {"metric_column": None, "groupby_column": None, "date_column": None}
