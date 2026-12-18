import pandas as pd
import pytest

from app.alerts.evaluator import AlertEvaluationError, evaluate_anomaly_rule, evaluate_threshold_rule


def test_threshold_rule_triggers_when_breached():
    df = pd.DataFrame({"revenue": [100, 200, 300]})  # sum = 600
    result = evaluate_threshold_rule(df, "revenue", "sum", "gt", 500)
    assert result["triggered"] is True
    assert result["observed_value"] == 600.0
    assert "breaches" in result["message"]


def test_threshold_rule_does_not_trigger_when_within_bounds():
    df = pd.DataFrame({"revenue": [100, 200, 300]})  # sum = 600
    result = evaluate_threshold_rule(df, "revenue", "sum", "gt", 1000)
    assert result["triggered"] is False
    assert "within bounds" in result["message"]


@pytest.mark.parametrize(
    "condition,threshold,expected",
    [
        ("gt", 599, True),
        ("gt", 600, False),
        ("gte", 600, True),
        ("lt", 601, True),
        ("lt", 600, False),
        ("lte", 600, True),
        ("eq", 600, True),
        ("eq", 601, False),
    ],
)
def test_threshold_rule_every_condition_operator(condition, threshold, expected):
    df = pd.DataFrame({"revenue": [100, 200, 300]})  # sum = 600
    result = evaluate_threshold_rule(df, "revenue", "sum", condition, threshold)
    assert result["triggered"] is expected


def test_threshold_rule_uses_mean_aggregation():
    df = pd.DataFrame({"revenue": [100, 200, 300]})  # mean = 200
    result = evaluate_threshold_rule(df, "revenue", "mean", "eq", 200)
    assert result["triggered"] is True
    assert result["observed_value"] == 200.0


def test_threshold_rule_raises_on_nonexistent_column():
    df = pd.DataFrame({"revenue": [1, 2, 3]})
    with pytest.raises(AlertEvaluationError):
        evaluate_threshold_rule(df, "does_not_exist", "sum", "gt", 0)


def _df_with_one_obvious_outlier():
    rows = [{"revenue": 100 + i, "units": 10 + i} for i in range(20)]
    rows.append({"revenue": 100_000, "units": 1})  # obvious outlier
    return pd.DataFrame(rows)


def test_anomaly_rule_triggers_on_a_planted_outlier():
    df = _df_with_one_obvious_outlier()
    result = evaluate_anomaly_rule(df, ["revenue", "units"])
    assert result["triggered"] is True
    assert result["details"]["anomaly_count"] >= 1
    assert result["details"]["worst_anomaly"] is not None


def test_anomaly_rule_does_not_trigger_on_uniform_data():
    rows = [{"revenue": 100 + i, "units": 10 + i} for i in range(20)]  # no outlier appended
    df = pd.DataFrame(rows)
    result = evaluate_anomaly_rule(df, ["revenue", "units"])
    assert result["triggered"] is False
    assert result["details"]["anomaly_count"] == 0


def test_anomaly_rule_raises_on_insufficient_rows():
    df = pd.DataFrame({"value": [1.0, 2.0, 3.0]})
    with pytest.raises(AlertEvaluationError):
        evaluate_anomaly_rule(df, ["value"])


def test_anomaly_rule_raises_on_nonexistent_column():
    df = pd.DataFrame({"value": list(range(20))})
    with pytest.raises(AlertEvaluationError):
        evaluate_anomaly_rule(df, ["does_not_exist"])
