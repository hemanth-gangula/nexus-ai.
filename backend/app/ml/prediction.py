"""Prediction models: learn one column from the others.

A yes/no or category column (churned, plan, segment) is a classification; a
number with many values (revenue, days to pay) is a regression. Each method is
trained on 75% of the rows and scored on the other 25%, which it never saw, next
to a baseline that always guesses the most common answer (or the average), so a
score means something. The method that does best on the held-out rows is used.

Which columns matter is measured directly: shuffle one column in the held-out
rows and see how much worse the predictions get (permutation importance).

`sklearn.ensemble` (random forests, boosting) and `sklearn.inspection` are
blocked on the development machine by Windows Application Control, so the
methods are logistic/linear regression and a decision tree, and permutation
importance is computed here.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier, DummyRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
    precision_score,
    r2_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.tree import DecisionTreeClassifier, DecisionTreeRegressor

MIN_ROWS = 20
MAX_CLASSES = 20
MAX_TRAIN_ROWS = 100_000
TEST_FRACTION = 0.25
RANDOM_STATE = 42
PERMUTATION_REPEATS = 5
SAMPLE_PREDICTIONS = 50

CLASSIFICATION_METHODS = ("logistic_regression", "decision_tree")
REGRESSION_METHODS = ("linear_regression", "decision_tree")
METHOD_LABELS = {
    "logistic_regression": "Logistic regression",
    "linear_regression": "Linear regression",
    "decision_tree": "Decision tree (depth 5)",
    "baseline": "Baseline",
}
# Values that usually mean "yes, it happened" in a yes/no column.
_POSITIVE_WORDS = {"yes", "y", "true", "1", "churned", "churn", "left", "won", "paid", "positive", "fraud", "default"}


class InsufficientDataError(Exception):
    pass


class InvalidColumnError(Exception):
    pass


@dataclass
class _Features:
    numeric: list[str]
    categorical: list[str]
    skipped: list[dict]

    @property
    def used(self) -> list[str]:
        return self.numeric + self.categorical


def _label(value) -> str:
    """Class labels as text: 1.0 and 1 are both '1'."""
    if isinstance(value, (float, np.floating)) and float(value).is_integer():
        return str(int(value))
    if isinstance(value, (bool, np.bool_)):
        return "true" if value else "false"
    return str(value).strip()


def _is_numeric(series: pd.Series) -> bool:
    if pd.api.types.is_bool_dtype(series):
        return False
    if pd.api.types.is_numeric_dtype(series):
        return True
    converted = pd.to_numeric(series.dropna(), errors="coerce")
    return len(converted) > 0 and converted.notna().mean() >= 0.95


def detect_task(target: pd.Series) -> str:
    """Regression for numbers with many distinct values, classification otherwise."""
    values = target.dropna()
    if _is_numeric(values):
        numbers = pd.to_numeric(values, errors="coerce").dropna()
        distinct = numbers.nunique()
        whole = bool((numbers % 1 == 0).all())
        if distinct > MAX_CLASSES or (not whole and distinct > 2):
            return "regression"
    return "classification"


def _choose_features(df: pd.DataFrame, target: str, requested: list[str] | None) -> _Features:
    columns = requested if requested else [c for c in df.columns if c != target]
    for c in columns:
        if c not in df.columns:
            raise InvalidColumnError(f"Column '{c}' does not exist in this dataset")
    if target in columns:
        raise InvalidColumnError(f"'{target}' is what's being predicted, so it can't also be an input column")
    numeric, categorical, skipped = [], [], []
    rows = len(df)
    for c in columns:
        series = df[c]
        non_null = series.dropna()
        if non_null.empty:
            skipped.append({"column": c, "reason": "has no values"})
        elif non_null.nunique() == 1:
            skipped.append({"column": c, "reason": "has the same value in every row"})
        elif pd.api.types.is_datetime64_any_dtype(series) or _looks_like_dates(non_null):
            skipped.append({"column": c, "reason": "is a date, and dates aren't used as inputs"})
        elif _is_numeric(series):
            numeric.append(c)
        elif non_null.nunique() > 50 and non_null.nunique() > 0.5 * rows:
            # A name or ID: unique per row, so it can't generalise to new rows.
            skipped.append({"column": c, "reason": "is different in almost every row, like a name or ID"})
        else:
            categorical.append(c)
    if not numeric and not categorical:
        raise InvalidColumnError("None of the input columns can be used: " + "; ".join(f"{s['column']} {s['reason']}" for s in skipped))
    return _Features(numeric, categorical, skipped)


def _looks_like_dates(values: pd.Series) -> bool:
    if values.dtype != object:
        return False
    sample = values.astype(str).head(50)
    if not sample.str.contains(r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}", regex=True).mean() >= 0.9:
        return False
    return pd.to_datetime(sample, errors="coerce", format="mixed").notna().mean() >= 0.9


def _prepare_inputs(df: pd.DataFrame, features: _Features) -> pd.DataFrame:
    X = pd.DataFrame(index=df.index)
    for c in features.numeric:
        X[c] = pd.to_numeric(df[c], errors="coerce") if c in df.columns else np.nan
    for c in features.categorical:
        X[c] = df[c].map(lambda v: None if pd.isna(v) else _label(v)) if c in df.columns else None
        X[c] = X[c].astype(object)
    return X


def _preprocessor(features: _Features) -> ColumnTransformer:
    parts = []
    if features.numeric:
        parts.append(("numbers", Pipeline([("fill", SimpleImputer(strategy="median")), ("scale", StandardScaler())]), features.numeric))
    if features.categorical:
        parts.append((
            "categories",
            Pipeline([
                ("fill", SimpleImputer(strategy="constant", fill_value="(missing)")),
                ("encode", OneHotEncoder(handle_unknown="ignore", max_categories=30)),
            ]),
            features.categorical,
        ))
    return ColumnTransformer(parts)


def _estimator(task: str, method: str):
    if task == "classification":
        if method == "logistic_regression":
            # Balanced: a rare class (few churners) still counts, instead of always guessing "No".
            return LogisticRegression(max_iter=2000, class_weight="balanced")
        if method == "decision_tree":
            return DecisionTreeClassifier(max_depth=5, min_samples_leaf=5, class_weight="balanced", random_state=RANDOM_STATE)
        return DummyClassifier(strategy="most_frequent")
    if method == "linear_regression":
        return LinearRegression()
    if method == "decision_tree":
        return DecisionTreeRegressor(max_depth=5, min_samples_leaf=5, random_state=RANDOM_STATE)
    return DummyRegressor(strategy="mean")


def _pick_positive(classes: list[str], counts: pd.Series, requested: str | None) -> str | None:
    if len(classes) != 2:
        return None
    if requested is not None:
        if requested not in classes:
            raise InvalidColumnError(f"'{requested}' isn't one of the values: {', '.join(classes)}")
        return requested
    for c in classes:
        if c.lower() in _POSITIVE_WORDS:
            return c
    return str(counts.idxmin())  # the rarer answer is usually the one worth predicting


def _r(x: float | None, digits: int = 4) -> float | None:
    if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))):
        return None
    return round(float(x), digits)


def _score(task: str, y_true, y_pred, proba=None, positive: str | None = None, classes: list[str] | None = None) -> dict:
    if task == "regression":
        return {
            "mae": _r(mean_absolute_error(y_true, y_pred)),
            "rmse": _r(math.sqrt(mean_squared_error(y_true, y_pred))),
            "r2": _r(r2_score(y_true, y_pred)) if len(set(np.asarray(y_true).tolist())) > 1 else None,
        }
    scores = {"accuracy": _r(accuracy_score(y_true, y_pred))}
    if positive is not None:
        scores["precision"] = _r(precision_score(y_true, y_pred, pos_label=positive, zero_division=0))
        scores["recall"] = _r(recall_score(y_true, y_pred, pos_label=positive, zero_division=0))
        scores["f1"] = _r(f1_score(y_true, y_pred, pos_label=positive, zero_division=0))
        if proba is not None and len(set(y_true)) == 2:
            scores["roc_auc"] = _r(roc_auc_score([1 if y == positive else 0 for y in y_true], proba))
    else:
        scores["f1"] = _r(f1_score(y_true, y_pred, average="macro", labels=classes, zero_division=0))
    return scores


def _main_score(task: str, scores: dict) -> float:
    if task == "regression":
        return -(scores["mae"] if scores["mae"] is not None else float("inf"))
    return scores.get("f1") if scores.get("f1") is not None else scores["accuracy"]


def _positive_proba(model, X, positive: str | None):
    if positive is None or not hasattr(model, "predict_proba"):
        return None
    classes = list(model.classes_)
    if positive not in classes:
        return None
    return model.predict_proba(X)[:, classes.index(positive)]


def _permutation_importance(model, task, X_test, y_test, features: _Features, positive, classes) -> list[dict]:
    """How much worse the held-out predictions get when one column is shuffled."""
    rng = np.random.default_rng(RANDOM_STATE)

    def score(X):
        pred = model.predict(X)
        s = _score(task, y_test, pred, positive=positive, classes=classes)
        return -s["mae"] if task == "regression" else (s["f1"] if s.get("f1") is not None else s["accuracy"])

    base = score(X_test)
    out = []
    for c in features.used:
        drops = []
        for _ in range(PERMUTATION_REPEATS):
            shuffled = X_test.copy()
            shuffled[c] = rng.permutation(shuffled[c].to_numpy())
            drops.append(base - score(shuffled))
        out.append({"column": c, "importance": _r(float(np.mean(drops)))})
    out.sort(key=lambda d: d["importance"] or 0, reverse=True)
    return out


def _effect(df_target: pd.Series, column: pd.Series, task: str, positive: str | None, numeric: bool) -> str | None:
    """A plain sentence on how the column relates to the answer, from the data itself."""
    frame = pd.DataFrame({"x": column, "y": df_target}).dropna()
    if frame.empty:
        return None
    if task == "classification" and positive is not None:
        hit = frame["y"] == positive
        if numeric:
            x = pd.to_numeric(frame["x"], errors="coerce")
            a, b = x[hit].mean(), x[~hit].mean()
            if pd.isna(a) or pd.isna(b):
                return None
            return f"averages {_fmt(a)} where the answer is {positive}, {_fmt(b)} otherwise"
        rates = hit.groupby(frame["x"].map(_label)).agg(["mean", "size"])
        rates = rates[rates["size"] >= 3]
        if len(rates) < 2:
            return None
        top = rates["mean"].idxmax()
        return f"{positive} for {rates.loc[top, 'mean'] * 100:.0f}% of rows with {top}, {hit.mean() * 100:.0f}% overall"
    if task == "regression":
        y = pd.to_numeric(frame["y"], errors="coerce")
        if numeric:
            corr = pd.to_numeric(frame["x"], errors="coerce").corr(y)
            if pd.isna(corr):
                return None
            if abs(corr) < 0.1:
                return f"no clear straight-line link (correlation {corr:.2f})"
            direction = "higher" if corr > 0 else "lower"
            return f"higher values go with {direction} answers (correlation {corr:.2f})"
        means = y.groupby(frame["x"].map(_label)).agg(["mean", "size"])
        means = means[means["size"] >= 3]
        if len(means) < 2:
            return None
        top = means["mean"].idxmax()
        return f"highest for {top} (average {_fmt(means.loc[top, 'mean'])}, overall {_fmt(y.mean())})"
    return None


def _fmt(x: float) -> str:
    return f"{x:,.0f}" if abs(x) >= 100 else f"{x:,.2f}".rstrip("0").rstrip(".")


@dataclass
class TrainedModel:
    task: str
    method: str
    pipeline: Pipeline
    features: _Features
    target: str
    positive: str | None
    classes: list[str] | None
    result: dict


def train(
    df: pd.DataFrame,
    target_column: str,
    feature_columns: list[str] | None = None,
    method: str = "auto",
    positive_class: str | None = None,
) -> TrainedModel:
    if target_column not in df.columns:
        raise InvalidColumnError(f"Column '{target_column}' does not exist in this dataset")
    features = _choose_features(df, target_column, feature_columns)
    data = df[df[target_column].notna()]
    rows_missing_target = int(len(df) - len(data))
    if len(data) < MIN_ROWS:
        raise InsufficientDataError(
            f"Need at least {MIN_ROWS} rows with a value in '{target_column}' to train and test a model; only {len(data)} have one."
        )
    sampled_from = None
    if len(data) > MAX_TRAIN_ROWS:
        sampled_from = len(data)
        data = data.sample(MAX_TRAIN_ROWS, random_state=RANDOM_STATE)

    task = detect_task(data[target_column])
    methods = CLASSIFICATION_METHODS if task == "classification" else REGRESSION_METHODS
    if method != "auto" and method not in methods:
        raise InvalidColumnError(
            f"'{method}' can't predict {'a category' if task == 'classification' else 'a number'}. Use one of: auto, {', '.join(methods)}"
        )

    X = _prepare_inputs(data, features)
    positive = classes = None
    if task == "classification":
        y = data[target_column].map(_label)
        counts = y.value_counts()
        classes = sorted(counts.index.tolist())
        if len(classes) < 2:
            raise InsufficientDataError(f"'{target_column}' has only one value ({classes[0]}), so there's nothing to predict.")
        if len(classes) > MAX_CLASSES:
            raise InvalidColumnError(f"'{target_column}' has {len(classes)} different values; predicting a category works with up to {MAX_CLASSES}.")
        positive = _pick_positive(classes, counts, positive_class)
        stratify = y if counts.min() >= 2 else None
    else:
        y = pd.to_numeric(data[target_column], errors="coerce")
        stratify = None
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=TEST_FRACTION, random_state=RANDOM_STATE, stratify=stratify
    )

    def fit(m):
        pipe = Pipeline([("prepare", _preprocessor(features)), ("model", _estimator(task, m))])
        pipe.fit(X_train, y_train)
        pred = pipe.predict(X_test)
        proba = _positive_proba(pipe, X_test, positive)
        return pipe, pred, proba, _score(task, y_test.tolist(), pred, proba, positive, classes)

    baseline_pipe, _, _, baseline_scores = fit("baseline")
    candidates = {}
    for m in methods if method == "auto" else (method,):
        candidates[m] = fit(m)
    chosen = max(candidates, key=lambda m: _main_score(task, candidates[m][3]))
    pipeline, pred, proba, scores = candidates[chosen]

    comparison = [
        {"method": m, "label": METHOD_LABELS[m], **candidates[m][3], "chosen": m == chosen} for m in candidates
    ] + [{"method": "baseline", "label": _baseline_label(task, y_train, target_column), **baseline_scores, "chosen": False}]

    importance = _permutation_importance(pipeline, task, X_test, y_test.tolist(), features, positive, classes)
    for item in importance:
        item["effect"] = _effect(data[target_column].map(_label) if task == "classification" else data[target_column],
                                 data[item["column"]], task, positive, item["column"] in features.numeric)

    result = {
        "task": task,
        "target_column": target_column,
        "method": chosen,
        "method_label": METHOD_LABELS[chosen],
        "features_used": features.used,
        "features_skipped": features.skipped,
        "rows_used": int(len(data)),
        "rows_missing_target": rows_missing_target,
        "sampled_from_rows": sampled_from,
        "train_rows": int(len(X_train)),
        "test_rows": int(len(X_test)),
        "metrics": scores,
        "baseline_metrics": baseline_scores,
        "comparison": comparison,
        "feature_importance": importance,
        "summary": _summary(task, scores, baseline_scores, positive, y_train, target_column),
        "sample_predictions": _sample(X_test, y_test, pred, proba, task),
    }
    if task == "classification":
        result["classes"] = classes
        result["positive_class"] = positive
        result["class_counts"] = {str(k): int(v) for k, v in y.value_counts().items()}
        result["confusion_matrix"] = {
            "labels": classes,
            "matrix": confusion_matrix(y_test.tolist(), pred, labels=classes).tolist(),
        }
    return TrainedModel(task, chosen, pipeline, features, target_column, positive, classes, result)


def _baseline_label(task: str, y_train: pd.Series, target: str) -> str:
    if task == "classification":
        return f"Baseline: always guess {y_train.value_counts().idxmax()}"
    return f"Baseline: always guess the average ({_fmt(float(y_train.mean()))})"


def _summary(task, scores, baseline, positive, y_train, target) -> str:
    if task == "regression":
        line = f"On rows it never saw, predictions of {target} are off by {_fmt(scores['mae'])} on average"
        line += f", versus {_fmt(baseline['mae'])} by always guessing the average."
        if scores.get("r2") is not None:
            line += f" It explains {max(scores['r2'], 0) * 100:.0f}% of the variation (R²)."
        return line
    most_common = y_train.value_counts().idxmax()
    line = (
        f"Right for {scores['accuracy'] * 100:.0f}% of rows it never saw, versus "
        f"{baseline['accuracy'] * 100:.0f}% by always guessing {most_common}."
    )
    if positive is not None and scores.get("recall") is not None:
        line += (
            f" It finds {scores['recall'] * 100:.0f}% of the {positive} rows, and "
            f"{scores['precision'] * 100:.0f}% of the rows it flags as {positive} really are."
        )
    return line


def _sample(X_test, y_test, pred, proba, task) -> list[dict]:
    rows = []
    for i, (idx, actual) in enumerate(zip(X_test.index[:SAMPLE_PREDICTIONS], y_test.tolist()[:SAMPLE_PREDICTIONS])):
        item = {"row_index": int(idx), "actual": actual if task == "classification" else _r(actual), "predicted": pred[i] if task == "classification" else _r(pred[i])}
        if proba is not None:
            item["probability"] = _r(proba[i], 3)
        rows.append(item)
    return rows


def predict_rows(model: TrainedModel, df: pd.DataFrame) -> pd.DataFrame:
    """`df` with the prediction added (and the chance of the positive answer).
    Input columns missing from `df` are treated as empty."""
    X = _prepare_inputs(df, model.features)
    out = df.copy()
    pred = model.pipeline.predict(X)
    out[f"predicted_{model.target}"] = pred if model.task == "classification" else np.round(pred, 4)
    proba = _positive_proba(model.pipeline, X, model.positive)
    if proba is not None:
        out[f"chance_{model.target}_is_{model.positive}"] = np.round(proba, 4)
    return out
