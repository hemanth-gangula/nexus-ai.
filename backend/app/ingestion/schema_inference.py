import pandas as pd


def _infer_column_type(series: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(series):
        return "boolean"
    if pd.api.types.is_integer_dtype(series):
        return "integer"
    if pd.api.types.is_float_dtype(series):
        return "float"

    non_null = series.dropna()
    if non_null.empty:
        return "string"

    # Attempt a non-destructive date parse on a sample before committing to
    # "string" - this is schema inference, never a mutation of the source data.
    sample = non_null.head(min(50, len(non_null)))
    parsed_dates = pd.to_datetime(sample, errors="coerce", format="mixed")
    if parsed_dates.notna().mean() >= 0.9:
        return "datetime"

    numeric_attempt = pd.to_numeric(sample, errors="coerce")
    if numeric_attempt.notna().mean() >= 0.9:
        return "float" if (numeric_attempt % 1 != 0).any() else "integer"

    return "string"


def infer_schema(df: pd.DataFrame) -> list[dict]:
    columns = []
    for position, column_name in enumerate(df.columns):
        series = df[column_name]
        sample_values = series.dropna().head(5).astype(str).tolist()
        columns.append(
            {
                "name": str(column_name),
                "position": position,
                "inferred_type": _infer_column_type(series),
                "null_count": int(series.isna().sum()),
                "unique_count": int(series.nunique(dropna=True)),
                "sample_values": sample_values,
            }
        )
    return columns
