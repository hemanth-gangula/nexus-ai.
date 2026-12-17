import pandas as pd
import pytest

from app.ml.anomaly_detection import InsufficientDataError, InvalidColumnError, detect_anomalies


def _df_with_one_obvious_outlier():
    rows = [{"revenue": 100 + i, "units": 10 + i} for i in range(20)]
    rows.append({"revenue": 100_000, "units": 1})  # obvious outlier
    return pd.DataFrame(rows)


def test_detect_anomalies_finds_the_obvious_outlier():
    df = _df_with_one_obvious_outlier()
    result = detect_anomalies(df, ["revenue", "units"], contamination=0.05)
    assert result["anomaly_count"] >= 1
    flagged_indices = {a["row_index"] for a in result["anomalies"]}
    assert 20 in flagged_indices  # the row we appended


def test_detect_anomalies_rejects_invalid_column():
    df = _df_with_one_obvious_outlier()
    with pytest.raises(InvalidColumnError):
        detect_anomalies(df, ["does_not_exist"])


def test_detect_anomalies_refuses_on_insufficient_data():
    df = pd.DataFrame({"revenue": [1, 2, 3]})
    with pytest.raises(InsufficientDataError):
        detect_anomalies(df, ["revenue"])


def test_detect_anomalies_skips_rows_with_missing_values():
    rows = [{"revenue": 100 + i, "units": 10 + i} for i in range(15)]
    df = pd.DataFrame(rows)
    df.loc[0, "revenue"] = None
    result = detect_anomalies(df, ["revenue", "units"])
    assert result["rows_skipped_missing_values"] == 1
    assert result["rows_evaluated"] == 14
