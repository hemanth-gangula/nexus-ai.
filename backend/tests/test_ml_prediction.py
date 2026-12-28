"""Prediction models: classification and regression, scored on held-out rows."""

import csv
import io

import numpy as np
import pandas as pd
import pytest

from app.ml.prediction import InsufficientDataError, InvalidColumnError, detect_task, predict_rows, train
from tests.org_helpers import add_member, auth, register


def customers(n=400, seed=7, with_target=True) -> pd.DataFrame:
    """Customers whose churn depends on contract, tenure and support calls (not on plan noise)."""
    rng = np.random.default_rng(seed)
    contract = rng.choice(["Month-to-month", "One year", "Two year"], n, p=[0.5, 0.3, 0.2])
    plan = rng.choice(["Basic", "Standard", "Premium"], n, p=[0.4, 0.4, 0.2])
    tenure = rng.integers(1, 72, n)
    charges = np.round(np.select([plan == "Basic", plan == "Standard"], [25, 55], 90) + rng.normal(0, 8, n), 2)
    calls = rng.poisson(1.5, n)
    logit = -1.2 + 2.5 * (contract == "Month-to-month") - 1.2 * (contract == "Two year") - 0.06 * tenure + 0.7 * calls
    churn = rng.random(n) < 1 / (1 + np.exp(-logit))
    df = pd.DataFrame({
        "customer_id": [f"C{i:05d}" for i in range(n)],
        "signup_date": pd.date_range("2021-01-01", periods=n, freq="D").strftime("%Y-%m-%d"),
        "plan": plan, "contract": contract, "tenure_months": tenure, "monthly_charges": charges, "support_calls": calls,
    })
    if with_target:
        df["churned"] = np.where(churn, "Yes", "No")
    return df


def test_task_detection():
    assert detect_task(pd.Series(["Yes", "No", "Yes"])) == "classification"
    assert detect_task(pd.Series([0, 1, 1, 0])) == "classification"
    assert detect_task(pd.Series([1.5, 2.25, 3.75, 9.0])) == "regression"
    assert detect_task(pd.Series(range(100))) == "regression"
    assert detect_task(pd.Series([1, 2, 3, 4, 5] * 10)) == "classification"  # a 1-5 rating


def test_churn_classification_beats_the_baseline_and_finds_the_drivers():
    model = train(customers(), "churned")
    r = model.result
    assert r["task"] == "classification" and r["positive_class"] == "Yes" and r["classes"] == ["No", "Yes"]
    assert r["train_rows"] == 300 and r["test_rows"] == 100 and r["rows_used"] == 400
    # The ID and the date aren't used as inputs, and say why.
    assert {s["column"] for s in r["features_skipped"]} == {"customer_id", "signup_date"}
    assert set(r["features_used"]) == {"tenure_months", "monthly_charges", "support_calls", "plan", "contract"}
    # Better than always guessing the common answer, and it finds churners the baseline never does.
    assert r["metrics"]["accuracy"] > r["baseline_metrics"]["accuracy"]
    assert r["metrics"]["f1"] > 0.5 and r["baseline_metrics"]["f1"] == 0
    assert r["metrics"]["roc_auc"] > 0.75
    assert [c["method"] for c in r["comparison"]] == ["logistic_regression", "decision_tree", "baseline"]
    assert sum(c["chosen"] for c in r["comparison"]) == 1
    assert r["comparison"][-1]["label"] == "Baseline: always guess No"
    # The columns that drive churn rank above the ones that don't.
    ranked = [f["column"] for f in r["feature_importance"]]
    assert set(ranked[:3]) == {"contract", "tenure_months", "support_calls"}
    contract = next(f for f in r["feature_importance"] if f["column"] == "contract")
    assert contract["effect"].startswith("Yes for ") and "Month-to-month" in contract["effect"]
    tenure = next(f for f in r["feature_importance"] if f["column"] == "tenure_months")
    assert "where the answer is Yes" in tenure["effect"]
    cm = r["confusion_matrix"]
    assert cm["labels"] == ["No", "Yes"] and sum(map(sum, cm["matrix"])) == 100
    assert r["summary"].startswith("Right for ") and "of the Yes rows" in r["summary"]
    assert len(r["sample_predictions"]) == 50 and 0 <= r["sample_predictions"][0]["probability"] <= 1
    # Same data, same result: the split and the models are seeded.
    assert train(customers(), "churned").result["metrics"] == r["metrics"]


def test_scoring_new_rows():
    model = train(customers(), "churned", method="logistic_regression")
    current = customers(30, seed=11, with_target=False)
    scored = predict_rows(model, current)
    assert list(scored.columns[-2:]) == ["predicted_churned", "chance_churned_is_Yes"]
    assert set(scored["predicted_churned"]) <= {"Yes", "No"}
    # Month-to-month customers with short tenure and many calls are scored as riskier.
    risky = pd.DataFrame([{"plan": "Basic", "contract": "Month-to-month", "tenure_months": 2, "monthly_charges": 25, "support_calls": 5}])
    safe = pd.DataFrame([{"plan": "Basic", "contract": "Two year", "tenure_months": 70, "monthly_charges": 25, "support_calls": 0}])
    assert predict_rows(model, risky)["chance_churned_is_Yes"][0] > 0.8 > 0.2 > predict_rows(model, safe)["chance_churned_is_Yes"][0]


def test_regression_and_multiclass():
    df = customers()
    reg = train(df, "monthly_charges", feature_columns=["plan", "tenure_months"])
    r = reg.result
    assert r["task"] == "regression" and r["features_used"] == ["tenure_months", "plan"]
    assert r["metrics"]["mae"] < r["baseline_metrics"]["mae"] / 2 and r["metrics"]["r2"] > 0.8
    assert r["feature_importance"][0]["column"] == "plan" and "highest for Premium" in r["feature_importance"][0]["effect"]
    assert "confusion_matrix" not in r and r["summary"].startswith("On rows it never saw")
    assert "predicted_monthly_charges" in predict_rows(reg, df).columns

    multi = train(df, "plan", feature_columns=["monthly_charges"]).result
    assert multi["task"] == "classification" and multi["positive_class"] is None
    assert multi["classes"] == ["Basic", "Premium", "Standard"] and multi["metrics"]["accuracy"] > 0.9


def test_positive_class_and_bad_inputs():
    df = customers()
    assert train(df, "churned", positive_class="No").result["positive_class"] == "No"
    cases = [
        (dict(target_column="nope"), InvalidColumnError, "does not exist"),
        (dict(target_column="churned", feature_columns=["churned", "plan"]), InvalidColumnError, "can't also be an input"),
        (dict(target_column="churned", feature_columns=["customer_id"]), InvalidColumnError, "like a name or ID"),
        (dict(target_column="churned", positive_class="Maybe"), InvalidColumnError, "isn't one of the values"),
        (dict(target_column="churned", method="linear_regression"), InvalidColumnError, "can't predict a category"),
        (dict(target_column="customer_id"), InvalidColumnError, "has 400 different values"),
    ]
    for kwargs, error, message in cases:
        with pytest.raises(error, match=message):
            train(df, **kwargs)
    with pytest.raises(InsufficientDataError, match="only 10 have one"):
        train(df.head(10), "churned")
    with pytest.raises(InsufficientDataError, match="has only one value"):
        train(df.assign(churned="No"), "churned")
    # Rows without an answer are left out of training, and counted.
    gaps = df.copy()
    gaps.loc[:39, "churned"] = None
    assert train(gaps, "churned").result["rows_missing_target"] == 40


async def _upload(client, token, org, name, df):
    r = await client.post(
        "/api/v1/ingestion/upload", headers=auth(token), data={"organization_id": org},
        files={"file": (name, df.to_csv(index=False).encode(), "text/csv")},
    )
    assert r.status_code == 201, r.text
    return r.json()["dataset"]["id"]


@pytest.mark.asyncio
async def test_prediction_api_download_and_registry(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org = await register(async_client, "predict1@example.com")
    params = {"organization_id": org}
    ds = await _upload(async_client, token, org, "customers.csv", customers())
    current = await _upload(async_client, token, org, "current.csv", customers(25, seed=11, with_target=False))
    unrelated = await _upload(async_client, token, org, "other.csv", pd.DataFrame({"a": range(5), "b": range(5)}))

    r = await async_client.post(f"/api/v1/ml/datasets/{ds}/predict", headers=auth(token), params=params, json={"target_column": "churned"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["task"] == "classification" and body["metrics"]["accuracy"] > body["baseline_metrics"]["accuracy"]

    bad = await async_client.post(f"/api/v1/ml/datasets/{ds}/predict", headers=auth(token), params=params, json={"target_column": "nope"})
    assert bad.status_code == 422 and "does not exist" in bad.json()["detail"]

    # This dataset's rows with predictions.
    d = await async_client.post(f"/api/v1/ml/datasets/{ds}/predict/download", headers=auth(token), params=params, json={"target_column": "churned"})
    assert d.status_code == 200 and 'filename="customers-predictions.csv"' in d.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(d.text.lstrip("\ufeff"))))
    assert len(rows) == 400 and {"churned", "predicted_churned", "chance_churned_is_Yes"} <= set(rows[0])

    # Another dataset (current customers, no answer yet) scored by the model trained here.
    d = await async_client.post(
        f"/api/v1/ml/datasets/{ds}/predict/download", headers=auth(token), params=params,
        json={"target_column": "churned", "apply_to_dataset_id": current},
    )
    assert d.status_code == 200 and 'filename="current-predictions.csv"' in d.headers["content-disposition"]
    rows = list(csv.DictReader(io.StringIO(d.text.lstrip("\ufeff"))))
    assert len(rows) == 25 and "churned" not in rows[0] and rows[0]["predicted_churned"] in ("Yes", "No")
    d = await async_client.post(
        f"/api/v1/ml/datasets/{ds}/predict/download", headers=auth(token), params=params,
        json={"target_column": "churned", "apply_to_dataset_id": unrelated},
    )
    assert d.status_code == 422 and "doesn't have the columns the model uses" in d.json()["detail"]

    # Saved to the registry, with versions per target.
    save = {"kind": "prediction", "parameters": {"target_column": "churned"}}
    first = await async_client.post(f"/api/v1/ml/datasets/{ds}/models", headers=auth(token), params=params, json=save)
    assert first.status_code == 201, first.text
    model = first.json()
    assert model["name"] == "Predict churned" and model["version"] == 1 and model["target"] == "churned"
    assert model["metrics"]["task"] == "classification" and model["metrics"]["accuracy"] == body["metrics"]["accuracy"]
    assert model["metrics"]["baseline"] == body["baseline_metrics"]["accuracy"]
    assert model["parameters"] == {"target_column": "churned", "feature_columns": [], "method": "auto", "positive_class": None}
    second = (await async_client.post(f"/api/v1/ml/datasets/{ds}/models", headers=auth(token), params=params, json=save)).json()
    assert second["version"] == 2
    listed = (await async_client.get("/api/v1/ml/models", headers=auth(token), params={**params, "kind": "prediction"})).json()
    assert len(listed) == 2
    bad = await async_client.post(
        f"/api/v1/ml/datasets/{ds}/models", headers=auth(token), params=params,
        json={"kind": "prediction", "parameters": {"target_column": "churned", "method": "magic"}},
    )
    assert bad.status_code == 422

    # Viewers can run and download predictions but not save them.
    viewer = await add_member(async_client, token, org, "predict1-viewer@example.com", "viewer")
    assert (await async_client.post(f"/api/v1/ml/datasets/{ds}/predict", headers=auth(viewer), params=params, json={"target_column": "churned"})).status_code == 200
    assert (await async_client.post(f"/api/v1/ml/datasets/{ds}/models", headers=auth(viewer), params=params, json=save)).status_code == 403

    # Another organization can't use these datasets.
    stranger, other_org = await register(async_client, "predict2@example.com", "Other Corp")
    r = await async_client.post(
        f"/api/v1/ml/datasets/{ds}/predict", headers=auth(stranger), params={"organization_id": other_org}, json={"target_column": "churned"}
    )
    assert r.status_code == 404
