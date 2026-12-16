"""Explainable data-quality scoring, per spec section 7: "Make the quality
score explainable. Show how it is calculated rather than presenting an
unexplained number." Every component below is a named, independently
inspectable sub-score in [0, 100], and the final score is their average."""

import pandas as pd


def _completeness_score(df: pd.DataFrame) -> float:
    if df.size == 0:
        return 0.0
    return 100.0 * (1 - df.isna().sum().sum() / df.size)


def _uniqueness_score(df: pd.DataFrame) -> float:
    if len(df) == 0:
        return 0.0
    duplicate_rows = df.duplicated().sum()
    return 100.0 * (1 - duplicate_rows / len(df))


def _consistency_score(column_profiles: list[dict]) -> float:
    """Penalizes columns whose values don't agree with their inferred type
    (e.g. a "numeric" column where some cells are text) - measured during
    schema inference as the fraction of non-null values matching the type."""
    if not column_profiles:
        return 0.0
    type_match_rates = [c["type_match_rate"] for c in column_profiles]
    return 100.0 * (sum(type_match_rates) / len(type_match_rates))


def compute_quality_score(df: pd.DataFrame, column_profiles: list[dict]) -> dict:
    completeness = _completeness_score(df)
    uniqueness = _uniqueness_score(df)
    consistency = _consistency_score(column_profiles)
    overall = round((completeness + uniqueness + consistency) / 3, 1)

    return {
        "overall_score": overall,
        "components": {
            "completeness": {
                "score": round(completeness, 1),
                "explanation": "Percentage of all cells that are not null/missing.",
            },
            "uniqueness": {
                "score": round(uniqueness, 1),
                "explanation": "Percentage of rows that are not exact duplicates of another row.",
            },
            "consistency": {
                "score": round(consistency, 1),
                "explanation": (
                    "Average, across columns, of the percentage of non-null values that match "
                    "that column's inferred type (e.g. a 'numeric' column where every non-null "
                    "value actually parses as a number scores 100 on this column)."
                ),
            },
        },
    }
