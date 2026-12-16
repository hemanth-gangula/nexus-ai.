import pandas as pd

from app.profiling.profiler import profile_column, profile_dataset
from app.profiling.quality_score import compute_quality_score


def test_profile_column_computes_statistics_for_numeric_column():
    series = pd.Series([10, 20, 30, 40, 1000], name="revenue")  # 1000 is an outlier
    profile = profile_column(series, "integer")
    assert profile["row_count"] == 5
    assert profile["null_count"] == 0
    assert profile["statistics"]["min"] == 10
    assert profile["statistics"]["max"] == 1000
    assert profile["statistics"]["outlier_count"] == 1


def test_profile_column_reports_nulls_and_cardinality():
    series = pd.Series(["a", "a", "b", None], name="region")
    profile = profile_column(series, "string")
    assert profile["null_count"] == 1
    assert profile["null_percentage"] == 25.0
    assert profile["unique_count"] == 2


def test_type_match_rate_flags_inconsistent_numeric_column():
    series = pd.Series(["10", "20", "not-a-number"], name="amount")
    profile = profile_column(series, "integer")
    assert profile["type_match_rate"] < 1.0


def test_quality_score_is_explainable_with_named_components():
    df = pd.DataFrame({"a": [1, 2, 3], "b": [4, 5, 6]})
    column_profiles = [
        {"type_match_rate": 1.0},
        {"type_match_rate": 1.0},
    ]
    result = compute_quality_score(df, column_profiles)
    assert result["overall_score"] == 100.0
    assert set(result["components"].keys()) == {"completeness", "uniqueness", "consistency"}
    for component in result["components"].values():
        assert "explanation" in component and len(component["explanation"]) > 10


def test_quality_score_penalizes_duplicates_and_nulls():
    df = pd.DataFrame({"a": [1, 1, None], "b": [2, 2, None]})
    column_profiles = [{"type_match_rate": 1.0}, {"type_match_rate": 1.0}]
    result = compute_quality_score(df, column_profiles)
    assert result["overall_score"] < 100.0
    assert result["components"]["uniqueness"]["score"] < 100.0
    assert result["components"]["completeness"]["score"] < 100.0


def test_profile_dataset_end_to_end():
    df = pd.DataFrame(
        {
            "region": ["East", "West", "East", "East"],
            "revenue": [100, 200, 150, 150],
        }
    )
    result = profile_dataset(df, {"region": "string", "revenue": "integer"})
    assert result["row_count"] == 4
    assert result["column_count"] == 2
    assert result["duplicate_row_count"] == 1
    assert len(result["columns"]) == 2
    assert 0 <= result["quality_score"]["overall_score"] <= 100
