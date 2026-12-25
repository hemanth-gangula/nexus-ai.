"""Reusable ETL transformation steps. Each function takes a DataFrame and
returns (new_df, change_summary) - the input DataFrame is never mutated in
place, so "preview" and "apply" can share the exact same code path and the
original uploaded data is always preserved untouched by construction."""

import pandas as pd

_FILTER_OPERATORS = {"eq", "ne", "gt", "gte", "lt", "lte", "contains", "is_null", "not_null"}
_FILL_STRATEGIES = {"mean", "median", "mode", "constant"}
_AGG_FUNCS = {"sum", "mean", "count", "min", "max"}
_TEXT_CASES = {"lower", "upper", "title"}
_TARGET_TYPES = {"integer", "float", "string", "datetime", "boolean"}


class InvalidTransformationError(Exception):
    pass


def _require_column(df: pd.DataFrame, column: str) -> None:
    if column not in df.columns:
        raise InvalidTransformationError(f"Column '{column}' does not exist in this dataset")


def rename_columns(df: pd.DataFrame, mapping: dict[str, str]) -> tuple[pd.DataFrame, str]:
    if not isinstance(mapping, dict) or not mapping:
        raise InvalidTransformationError("Choose a column to rename")
    for col, new_name in mapping.items():
        _require_column(df, col)
        if not isinstance(new_name, str) or not new_name.strip():
            raise InvalidTransformationError(f"Enter a new name for '{col}'")
    mapping = {col: new_name.strip() for col, new_name in mapping.items()}
    resulting = [mapping.get(c, c) for c in df.columns]
    clashes = sorted({c for c in resulting if resulting.count(c) > 1})
    if clashes:
        raise InvalidTransformationError(f"Renaming would give two columns the name '{clashes[0]}'")
    new_df = df.rename(columns=mapping)
    return new_df, f"Renamed columns: {mapping}"


def filter_rows(df: pd.DataFrame, column: str, operator: str, value=None) -> tuple[pd.DataFrame, str]:
    _require_column(df, column)
    if operator not in _FILTER_OPERATORS:
        raise InvalidTransformationError(f"Unknown filter operator '{operator}'. Supported: {sorted(_FILTER_OPERATORS)}")

    if operator not in {"is_null", "not_null"} and (value is None or str(value).strip() == ""):
        raise InvalidTransformationError(f"Enter a value to compare '{column}' with")

    series = df[column]
    if operator == "is_null":
        mask = series.isna()
    elif operator == "not_null":
        mask = series.notna()
    elif operator == "contains":
        mask = series.astype(str).str.contains(str(value), na=False)
    else:
        numeric_series = pd.to_numeric(series, errors="coerce")
        numeric_value = pd.to_numeric(pd.Series([value]), errors="coerce").iloc[0]
        comparable = numeric_series if pd.notna(numeric_value) else series
        compare_value = numeric_value if pd.notna(numeric_value) else value
        if operator == "eq":
            mask = comparable == compare_value
        elif operator == "ne":
            mask = comparable != compare_value
        elif operator == "gt":
            mask = comparable > compare_value
        elif operator == "gte":
            mask = comparable >= compare_value
        elif operator == "lt":
            mask = comparable < compare_value
        else:  # lte
            mask = comparable <= compare_value

    new_df = df[mask].reset_index(drop=True)
    return new_df, f"Filtered '{column}' {operator} {value!r}: {len(df)} -> {len(new_df)} rows"


def convert_type(df: pd.DataFrame, column: str, target_type: str) -> tuple[pd.DataFrame, str]:
    _require_column(df, column)
    if target_type not in _TARGET_TYPES:
        raise InvalidTransformationError(f"Unknown target type '{target_type}'. Supported: {sorted(_TARGET_TYPES)}")

    new_df = df.copy()
    before_non_null = new_df[column].notna().sum()

    if target_type == "integer":
        new_df[column] = pd.to_numeric(new_df[column], errors="coerce").astype("Int64")
    elif target_type == "float":
        new_df[column] = pd.to_numeric(new_df[column], errors="coerce")
    elif target_type == "datetime":
        new_df[column] = pd.to_datetime(new_df[column], errors="coerce", format="mixed")
    elif target_type == "boolean":
        new_df[column] = new_df[column].astype(str).str.strip().str.lower().map(
            {"true": True, "1": True, "yes": True, "false": False, "0": False, "no": False}
        )
    else:  # string
        new_df[column] = new_df[column].astype(str)

    after_non_null = new_df[column].notna().sum()
    newly_invalid = int(before_non_null - after_non_null)
    summary = f"Converted '{column}' to {target_type}"
    if newly_invalid > 0:
        summary += f" ({newly_invalid} values could not be converted and became null)"
    return new_df, summary


def fill_missing(df: pd.DataFrame, column: str, strategy: str, constant_value=None) -> tuple[pd.DataFrame, str]:
    _require_column(df, column)
    if strategy not in _FILL_STRATEGIES:
        raise InvalidTransformationError(f"Unknown fill strategy '{strategy}'. Supported: {sorted(_FILL_STRATEGIES)}")

    new_df = df.copy()
    null_count_before = int(new_df[column].isna().sum())

    if strategy == "constant":
        if constant_value is None or str(constant_value) == "":
            raise InvalidTransformationError(f"Enter the value to fill missing '{column}' cells with")
        fill_value = constant_value
    elif strategy == "mode":
        mode_values = new_df[column].mode(dropna=True)
        fill_value = mode_values.iloc[0] if not mode_values.empty else None
    else:
        numeric = pd.to_numeric(new_df[column], errors="coerce")
        fill_value = float(numeric.mean()) if strategy == "mean" else float(numeric.median())

    if fill_value is not None:
        new_df[column] = new_df[column].fillna(fill_value)

    return new_df, f"Filled {null_count_before} missing values in '{column}' using {strategy} ({fill_value!r})"


def drop_duplicate_rows(df: pd.DataFrame) -> tuple[pd.DataFrame, str]:
    before = len(df)
    new_df = df.drop_duplicates().reset_index(drop=True)
    removed = before - len(new_df)
    return new_df, f"Dropped {removed} duplicate rows: {before} -> {len(new_df)}"


def aggregate(
    df: pd.DataFrame, groupby_columns: list[str], agg_column: str, agg_func: str
) -> tuple[pd.DataFrame, str]:
    if not isinstance(groupby_columns, list) or not groupby_columns:
        raise InvalidTransformationError("Choose at least one column to group by")
    for col in groupby_columns:
        _require_column(df, col)
    _require_column(df, agg_column)
    if agg_column in groupby_columns:
        raise InvalidTransformationError(f"'{agg_column}' can't be both grouped by and summarised")
    if agg_func not in _AGG_FUNCS:
        raise InvalidTransformationError(f"Unknown aggregation '{agg_func}'. Supported: {sorted(_AGG_FUNCS)}")

    working = df.copy()
    if agg_func != "count":
        working[agg_column] = pd.to_numeric(working[agg_column], errors="coerce")

    new_df = working.groupby(groupby_columns, dropna=False)[agg_column].agg(agg_func).reset_index()
    new_df = new_df.rename(columns={agg_column: f"{agg_column}_{agg_func}"})
    return new_df, f"Aggregated by {groupby_columns}: {agg_func}({agg_column}) -> {len(new_df)} groups"


def standardize_text(df: pd.DataFrame, column: str, case: str = "lower", strip: bool = True) -> tuple[pd.DataFrame, str]:
    _require_column(df, column)
    if case not in _TEXT_CASES:
        raise InvalidTransformationError(f"Unknown case '{case}'. Supported: {sorted(_TEXT_CASES)}")

    new_df = df.copy()
    series = new_df[column].astype(str)
    if strip:
        series = series.str.strip()
    series = getattr(series.str, case)()
    new_df[column] = series
    return new_df, f"Standardized text in '{column}' (case={case}, strip={strip})"


STEP_HANDLERS = {
    "rename_columns": lambda df, p: rename_columns(df, p["mapping"]),
    "filter_rows": lambda df, p: filter_rows(df, p["column"], p["operator"], p.get("value")),
    "convert_type": lambda df, p: convert_type(df, p["column"], p["target_type"]),
    "fill_missing": lambda df, p: fill_missing(df, p["column"], p["strategy"], p.get("constant_value")),
    "drop_duplicate_rows": lambda df, p: drop_duplicate_rows(df),
    "aggregate": lambda df, p: aggregate(df, p["groupby_columns"], p["agg_column"], p["agg_func"]),
    "standardize_text": lambda df, p: standardize_text(df, p["column"], p.get("case", "lower"), p.get("strip", True)),
}


def apply_steps(df: pd.DataFrame, steps: list[dict]) -> tuple[pd.DataFrame, list[str]]:
    """Applies a sequence of transformation steps to a COPY of df, in order.
    The caller's original DataFrame is never touched - this is what makes
    preview and apply safe to share."""
    working = df.copy()
    summaries = []
    for number, step in enumerate(steps, start=1):
        step_type = step.get("type")
        handler = STEP_HANDLERS.get(step_type)
        if handler is None:
            raise InvalidTransformationError(
                f"Unknown transformation type '{step_type}'. Supported: {sorted(STEP_HANDLERS)}"
            )
        try:
            working, summary = handler(working, step.get("params") or {})
        except KeyError as exc:
            # A setting the step needs wasn't sent: a clear 422, not a server error.
            raise InvalidTransformationError(f"Step {number} ({step_type}) is missing the '{exc.args[0]}' setting") from None
        except InvalidTransformationError as exc:
            raise InvalidTransformationError(f"Step {number}: {exc}") from None
        summaries.append(summary)
    return working, summaries
