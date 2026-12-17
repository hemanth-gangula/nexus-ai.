import pandas as pd
import pytest

from app.ml.segmentation import InsufficientDataError, InvalidColumnError, segment


def _two_cluster_df():
    low = [{"revenue": 10 + i, "frequency": 1 + i % 2} for i in range(10)]
    high = [{"revenue": 1000 + i, "frequency": 20 + i % 2} for i in range(10)]
    return pd.DataFrame(low + high)


def test_segment_separates_two_distinct_groups():
    df = _two_cluster_df()
    result = segment(df, ["revenue", "frequency"], n_clusters=2)
    assert result["n_clusters"] == 2
    assert len(result["cluster_profiles"]) == 2
    assert result["silhouette_score"] > 0.5  # these two groups are obviously separable
    sizes = sorted(p["size"] for p in result["cluster_profiles"])
    assert sizes == [10, 10]


def test_segment_rejects_invalid_column():
    df = _two_cluster_df()
    with pytest.raises(InvalidColumnError):
        segment(df, ["does_not_exist"])


def test_segment_refuses_on_insufficient_data():
    df = pd.DataFrame({"revenue": [1, 2, 3]})
    with pytest.raises(InsufficientDataError):
        segment(df, ["revenue"], n_clusters=3)


def test_segment_row_assignments_cover_every_valid_row():
    df = _two_cluster_df()
    result = segment(df, ["revenue", "frequency"], n_clusters=2)
    assert len(result["row_cluster_assignments"]) == 20
