import pandas as pd

from app.analytics.descriptive import correlation_matrix, descriptive_stats


def test_descriptive_stats_computes_real_numbers_only_for_numeric_columns():
    df = pd.DataFrame({"revenue": [100, 200, 300], "region": ["East", "West", "East"]})
    result = descriptive_stats(df)
    assert "revenue" in result["numeric_columns"]
    assert "region" not in result["numeric_columns"]
    stats = result["numeric_columns"]["revenue"]
    assert stats["mean"] == 200.0
    assert stats["min"] == 100.0
    assert stats["max"] == 300.0


def test_correlation_matrix_detects_perfect_positive_correlation():
    df = pd.DataFrame({"a": [1, 2, 3, 4], "b": [2, 4, 6, 8]})
    result = correlation_matrix(df)
    assert result["columns"] == ["a", "b"]
    assert result["values"][0][1] == 1.0


def test_correlation_matrix_returns_empty_with_fewer_than_two_numeric_columns():
    df = pd.DataFrame({"region": ["East", "West"]})
    result = correlation_matrix(df)
    assert result["values"] == []
