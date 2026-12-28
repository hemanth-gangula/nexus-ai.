import pandas as pd

from app.profiling.distribution import column_distribution
from app.profiling.quality_score import compute_quality_score


def _type_match_rate(series: pd.Series, inferred_type: str) -> float:
    non_null = series.dropna()
    if non_null.empty:
        return 1.0

    if inferred_type == "integer":
        parsed = pd.to_numeric(non_null, errors="coerce")
        return float((parsed.notna() & (parsed % 1 == 0)).mean())
    if inferred_type == "float":
        parsed = pd.to_numeric(non_null, errors="coerce")
        return float(parsed.notna().mean())
    if inferred_type == "datetime":
        parsed = pd.to_datetime(non_null, errors="coerce", format="mixed")
        return float(parsed.notna().mean())
    if inferred_type == "boolean":
        return 1.0  # bool dtype columns are always internally consistent
    return 1.0  # "string" accepts anything


def profile_column(series: pd.Series, inferred_type: str) -> dict:
    non_null = series.dropna()
    profile = {
        "name": str(series.name),
        "inferred_type": inferred_type,
        "row_count": int(len(series)),
        "null_count": int(series.isna().sum()),
        "null_percentage": round(100.0 * series.isna().mean(), 2) if len(series) else 0.0,
        "unique_count": int(series.nunique(dropna=True)),
        "cardinality_ratio": round(series.nunique(dropna=True) / len(series), 4) if len(series) else 0.0,
        "type_match_rate": _type_match_rate(series, inferred_type),
        "distribution": column_distribution(series, inferred_type),
    }

    if inferred_type in ("integer", "float") and not non_null.empty:
        numeric = pd.to_numeric(non_null, errors="coerce").dropna()
        if not numeric.empty:
            q1, q3 = numeric.quantile(0.25), numeric.quantile(0.75)
            iqr = q3 - q1
            outlier_mask = (numeric < q1 - 1.5 * iqr) | (numeric > q3 + 1.5 * iqr)
            profile["statistics"] = {
                "min": float(numeric.min()),
                "max": float(numeric.max()),
                "mean": round(float(numeric.mean()), 4),
                "median": round(float(numeric.median()), 4),
                "std_dev": round(float(numeric.std()) if len(numeric) > 1 else 0.0, 4),
                "outlier_count": int(outlier_mask.sum()),
                # Values below the first or above the second count as outliers.
                "outlier_low": round(float(q1 - 1.5 * iqr), 4),
                "outlier_high": round(float(q3 + 1.5 * iqr), 4),
            }

    return profile


def profile_dataset(df: pd.DataFrame, inferred_types: dict[str, str]) -> dict:
    """`inferred_types` maps column name -> type string, as already computed
    by app.ingestion.schema_inference at upload time - profiling re-derives
    richer statistics but trusts the existing type classification rather
    than re-inferring it, so the two stay consistent."""
    column_profiles = [profile_column(df[col], inferred_types.get(col, "string")) for col in df.columns]
    quality = compute_quality_score(df, column_profiles)

    return {
        "row_count": len(df),
        "column_count": len(df.columns),
        "duplicate_row_count": int(df.duplicated().sum()),
        "columns": column_profiles,
        "quality_score": quality,
    }
