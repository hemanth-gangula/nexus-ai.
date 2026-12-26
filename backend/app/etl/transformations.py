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


_JOIN_HOWS = {
    "left": "keep every row of this dataset",
    "inner": "keep only rows that match",
    "outer": "keep every row of both datasets",
}
# A join whose other dataset repeats keys multiplies rows; past this it's refused.
MAX_JOIN_ROWS = 1_000_000


def _join_key(series: pd.Series) -> pd.Series:
    """Keys compared as text, so 7, 7.0 and "7" match and a number column can
    join a text one. Missing keys stay missing: they never match anything."""
    numeric = pd.to_numeric(series, errors="coerce")
    whole = numeric.notna() & (numeric == numeric.round())
    text = series.astype("string").str.strip()
    text = text.where(~whole, numeric.where(whole).astype("Int64").astype("string"))
    return text.where(series.notna() & (text != ""))


def _label(name: str) -> str:
    stem = name.rsplit(".", 1)[0] if "." in name else name
    cleaned = "".join(ch if ch.isalnum() else "_" for ch in stem.lower()).strip("_")
    return cleaned or "other"


def join_datasets(
    df: pd.DataFrame,
    other: pd.DataFrame,
    other_name: str,
    left_on: list[str],
    right_on: list[str],
    how: str = "left",
) -> tuple[pd.DataFrame, str]:
    """Adds the other dataset's columns to each row whose key columns match.

    Key columns of the other dataset are not repeated. Its other columns keep
    their names unless this dataset already has one, which then gets
    "_<other dataset>" on the end."""
    if how not in _JOIN_HOWS:
        raise InvalidTransformationError(f"Unknown join '{how}'. Supported: {sorted(_JOIN_HOWS)}")
    if isinstance(left_on, str):
        left_on = [left_on]
    if isinstance(right_on, str):
        right_on = [right_on]
    if not isinstance(left_on, list) or not left_on or not isinstance(right_on, list) or len(left_on) != len(right_on):
        raise InvalidTransformationError("Choose which column of each dataset to match on")
    if len(set(left_on)) != len(left_on) or len(set(right_on)) != len(right_on):
        raise InvalidTransformationError("Each column can be matched only once")
    for col in left_on:
        _require_column(df, col)
    for col in right_on:
        if col not in other.columns:
            raise InvalidTransformationError(f"Column '{col}' does not exist in {other_name}")

    keys = [f"__key{i}" for i in range(len(left_on))]
    left = df.copy()
    right = other.copy()
    left["__lpos"] = range(len(left))
    right["__rpos"] = range(len(right))
    originals = [f"__orig{i}" for i in range(len(left_on))]
    for key, original, lcol, rcol in zip(keys, originals, left_on, right_on):
        left[key] = _join_key(left[lcol])
        right[key] = _join_key(right[rcol])
        right[original] = right[rcol]

    # Name the other dataset's columns: its key columns go, clashes get a suffix.
    suffix = f"_{_label(other_name)}"
    renames = {}
    taken = set(left.columns)
    for col in other.columns:
        if col in right_on:
            continue
        new = col if col not in taken else f"{col}{suffix}"
        n = 2
        while new in taken:
            new, n = f"{col}{suffix}_{n}", n + 1
        renames[col] = new
        taken.add(new)
    right = right[keys + originals + ["__rpos"] + list(renames)].rename(columns=renames)

    # Refuse joins that would explode before building them.
    left_keys = left[keys].dropna()
    right_keys = right[keys].dropna()
    counts = left_keys.value_counts().rename("l").to_frame().join(right_keys.value_counts().rename("r"), how="inner")
    matched_pairs = int((counts["l"] * counts["r"]).sum()) if len(counts) else 0
    if matched_pairs + len(df) + len(other) > MAX_JOIN_ROWS:
        raise InvalidTransformationError(
            f"This join would make more than {MAX_JOIN_ROWS:,} rows, because the key repeats in both datasets. "
            "Match on more columns, or remove repeats first (e.g. Summarise by the key)."
        )

    has_key_l = left[keys].notna().all(axis=1)
    has_key_r = right[keys].notna().all(axis=1)
    merged = left[has_key_l].merge(right[has_key_r], on=keys, how=how, indicator=True)
    pieces = [merged]
    if how in ("left", "outer"):
        pieces.append(left[~has_key_l].assign(_merge="left_only"))
    if how == "outer":
        pieces.append(right[~has_key_r].assign(_merge="right_only"))
    pieces = [p for p in pieces if len(p)]
    result = pd.concat(pieces, ignore_index=True, sort=False) if len(pieces) > 1 else (pieces[0] if pieces else merged)
    # This dataset's row order, then rows only in the other dataset in its order.
    result = result.sort_values(["__lpos", "__rpos"], na_position="last", kind="stable")

    if how == "outer":
        # Rows only in the other dataset: this dataset's key columns take its values.
        only_right = result["_merge"] == "right_only"
        for original, lcol in zip(originals, left_on):
            result.loc[only_right, lcol] = result.loc[only_right, original]

    matched = int((result["_merge"] == "both").sum())
    unmatched_left = int((result["_merge"] == "left_only").sum())
    unmatched_right = int((result["_merge"] == "right_only").sum())
    ordered = list(df.columns) + list(renames.values())
    result = result[ordered].reset_index(drop=True)

    pairs = ", ".join(l if l == r else f"{l} = {r}" for l, r in zip(left_on, right_on))
    details = [f"{matched} matched"]
    if how != "inner" and unmatched_left:
        details.append(f"{unmatched_left} from this dataset had no match")
    if how == "outer" and unmatched_right:
        details.append(f"{unmatched_right} only in {other_name}")
    repeated = int(right_keys.duplicated().sum())
    if repeated:
        details.append(f"{other_name} repeats {repeated} key value{'s' if repeated != 1 else ''}, so some rows appear more than once")
    added = ", ".join(renames.values()) or "no new columns"
    return result, (
        f"Joined with {other_name} on {pairs} ({_JOIN_HOWS[how]}): {len(df)} -> {len(result)} rows; "
        f"{'; '.join(details)}. Added: {added}"
    )


STEP_HANDLERS = {
    "rename_columns": lambda df, p: rename_columns(df, p["mapping"]),
    "filter_rows": lambda df, p: filter_rows(df, p["column"], p["operator"], p.get("value")),
    "convert_type": lambda df, p: convert_type(df, p["column"], p["target_type"]),
    "fill_missing": lambda df, p: fill_missing(df, p["column"], p["strategy"], p.get("constant_value")),
    "drop_duplicate_rows": lambda df, p: drop_duplicate_rows(df),
    "aggregate": lambda df, p: aggregate(df, p["groupby_columns"], p["agg_column"], p["agg_func"]),
    "standardize_text": lambda df, p: standardize_text(df, p["column"], p.get("case", "lower"), p.get("strip", True)),
}


def joined_dataset_ids(steps: list[dict]) -> list[str]:
    """The other datasets that the join steps name, in order, without repeats."""
    ids: list[str] = []
    for step in steps:
        if step.get("type") == "join":
            value = str((step.get("params") or {}).get("dataset_id") or "")
            if value and value not in ids:
                ids.append(value)
    return ids


def apply_steps(
    df: pd.DataFrame, steps: list[dict], others: dict[str, tuple[str, pd.DataFrame]] | None = None
) -> tuple[pd.DataFrame, list[str]]:
    """Applies a sequence of transformation steps to a COPY of df, in order.
    The caller's original DataFrame is never touched - this is what makes
    preview and apply safe to share.

    `others` holds the datasets join steps may use, by id: (name, frame). The
    caller loads them, after checking they belong to the same organization."""
    working = df.copy()
    summaries = []
    for number, step in enumerate(steps, start=1):
        step_type = step.get("type")
        handler = STEP_HANDLERS.get(step_type)
        if handler is None and step_type != "join":
            raise InvalidTransformationError(
                f"Unknown transformation type '{step_type}'. Supported: {sorted([*STEP_HANDLERS, 'join'])}"
            )
        try:
            params = step.get("params") or {}
            if step_type == "join":
                other = (others or {}).get(str(params["dataset_id"]))
                if other is None:
                    raise InvalidTransformationError("The dataset to join with wasn't found")
                working, summary = join_datasets(
                    working, other[1], other[0], params["left_on"], params["right_on"], params.get("how", "left")
                )
            else:
                working, summary = handler(working, params)
        except KeyError as exc:
            # A setting the step needs wasn't sent: a clear 422, not a server error.
            raise InvalidTransformationError(f"Step {number} ({step_type}) is missing the '{exc.args[0]}' setting") from None
        except InvalidTransformationError as exc:
            raise InvalidTransformationError(f"Step {number}: {exc}") from None
        summaries.append(summary)
    return working, summaries
