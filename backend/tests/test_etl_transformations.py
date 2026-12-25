import re

import pandas as pd
import pytest

from app.etl.transformations import (
    InvalidTransformationError,
    aggregate,
    apply_steps,
    convert_type,
    drop_duplicate_rows,
    fill_missing,
    filter_rows,
    rename_columns,
    standardize_text,
)


@pytest.fixture()
def df():
    return pd.DataFrame(
        {
            "Region": [" East", "west ", "East", "East"],
            "revenue": ["100", "200", "100", None],
            "order_date": ["2026-01-01", "2026-02-01", "2026-01-01", "2026-03-01"],
        }
    )


def test_rename_columns_does_not_mutate_original(df):
    new_df, summary = rename_columns(df, {"Region": "region"})
    assert "region" in new_df.columns
    assert "Region" in df.columns  # original untouched
    assert "Renamed" in summary


def test_rename_columns_rejects_nonexistent_column(df):
    with pytest.raises(InvalidTransformationError):
        rename_columns(df, {"does_not_exist": "x"})


def test_filter_rows_numeric_comparison(df):
    new_df, summary = filter_rows(df, "revenue", "gt", "100")
    assert len(new_df) == 1
    assert new_df.iloc[0]["revenue"] == "200"
    assert "4 -> 1" in summary


def test_filter_rows_is_null(df):
    new_df, _ = filter_rows(df, "revenue", "is_null")
    assert len(new_df) == 1


def test_filter_rows_rejects_unknown_operator(df):
    with pytest.raises(InvalidTransformationError):
        filter_rows(df, "revenue", "not_a_real_operator")


def test_convert_type_to_integer_counts_newly_invalid_values():
    df = pd.DataFrame({"amount": ["10", "20", "not-a-number"]})
    new_df, summary = convert_type(df, "amount", "integer")
    assert new_df["amount"].isna().sum() == 1
    assert "1 values could not be converted" in summary


def test_convert_type_to_datetime(df):
    new_df, _ = convert_type(df, "order_date", "datetime")
    assert pd.api.types.is_datetime64_any_dtype(new_df["order_date"])


def test_fill_missing_with_mean():
    df = pd.DataFrame({"revenue": [10.0, 20.0, None]})
    new_df, summary = fill_missing(df, "revenue", "mean")
    assert new_df["revenue"].iloc[2] == 15.0
    assert "Filled 1 missing values" in summary


def test_fill_missing_with_constant():
    df = pd.DataFrame({"region": ["East", None]})
    new_df, _ = fill_missing(df, "region", "constant", constant_value="Unknown")
    assert new_df["region"].iloc[1] == "Unknown"


def test_drop_duplicate_rows_removes_exact_duplicates():
    df = pd.DataFrame({"a": [1, 1, 2], "b": [1, 1, 2]})
    new_df, summary = drop_duplicate_rows(df)
    assert len(new_df) == 2
    assert "Dropped 1 duplicate rows" in summary


def test_aggregate_sum_by_group():
    df = pd.DataFrame({"region": ["East", "East", "West"], "revenue": [100, 50, 200]})
    new_df, summary = aggregate(df, ["region"], "revenue", "sum")
    result = dict(zip(new_df["region"], new_df["revenue_sum"]))
    assert result == {"East": 150, "West": 200}


def test_standardize_text_lowercases_and_strips():
    df = pd.DataFrame({"region": [" East", "WEST "]})
    new_df, _ = standardize_text(df, "region", case="lower", strip=True)
    assert list(new_df["region"]) == ["east", "west"]


def test_apply_steps_chains_transformations_in_order(df):
    steps = [
        {"type": "standardize_text", "params": {"column": "Region", "case": "lower"}},
        {"type": "rename_columns", "params": {"mapping": {"Region": "region"}}},
        {"type": "convert_type", "params": {"column": "revenue", "target_type": "float"}},
        {"type": "fill_missing", "params": {"column": "revenue", "strategy": "mean"}},
    ]
    result_df, summaries = apply_steps(df, steps)
    assert "region" in result_df.columns
    assert result_df["region"].tolist() == ["east", "west", "east", "east"]
    assert result_df["revenue"].isna().sum() == 0
    assert len(summaries) == 4


def test_apply_steps_never_mutates_the_original_dataframe(df):
    original_columns = list(df.columns)
    apply_steps(df, [{"type": "rename_columns", "params": {"mapping": {"Region": "region"}}}])
    assert list(df.columns) == original_columns


def test_apply_steps_rejects_unknown_step_type(df):
    with pytest.raises(InvalidTransformationError):
        apply_steps(df, [{"type": "not_a_real_step", "params": {}}])


@pytest.mark.parametrize(
    ("step", "message"),
    [
        ({"type": "filter_rows", "params": {"column": "revenue"}}, "Step 1 (filter_rows) is missing the 'operator' setting"),
        ({"type": "filter_rows", "params": {"column": "revenue", "operator": "gt", "value": " "}}, "Enter a value to compare 'revenue' with"),
        ({"type": "fill_missing", "params": {"column": "revenue", "strategy": "constant"}}, "Enter the value to fill missing 'revenue'"),
        ({"type": "rename_columns", "params": {"mapping": {}}}, "Choose a column to rename"),
        ({"type": "rename_columns", "params": {"mapping": {"revenue": "  "}}}, "Enter a new name for 'revenue'"),
        ({"type": "rename_columns", "params": {"mapping": {"revenue": "region"}}}, "two columns the name 'region'"),
        ({"type": "aggregate", "params": {"groupby_columns": [], "agg_column": "revenue", "agg_func": "sum"}}, "at least one column to group by"),
        ({"type": "aggregate", "params": {"groupby_columns": ["revenue"], "agg_column": "revenue", "agg_func": "sum"}}, "both grouped by and summarised"),
        ({"type": "convert_type", "params": {}}, "missing the 'column' setting"),
    ],
)
def test_incomplete_steps_get_a_clear_message(step, message):
    df = pd.DataFrame({"region": ["East", "West"], "revenue": [1.0, None]})
    with pytest.raises(InvalidTransformationError, match=re.escape(message)):
        apply_steps(df, [step])


def test_errors_name_the_step_and_renames_are_trimmed():
    df = pd.DataFrame({"region": ["East"], "revenue": [1.0]})
    out, _ = apply_steps(df, [{"type": "rename_columns", "params": {"mapping": {"revenue": " sales "}}}])
    assert list(out.columns) == ["region", "sales"]
    with pytest.raises(InvalidTransformationError, match=r"^Step 2: Column 'revenue' does not exist"):
        apply_steps(df, [
            {"type": "rename_columns", "params": {"mapping": {"revenue": "sales"}}},
            {"type": "convert_type", "params": {"column": "revenue", "target_type": "float"}},
        ])
