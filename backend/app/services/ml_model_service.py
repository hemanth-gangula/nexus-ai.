"""The ML model registry: saves runs with versions, compares them and
checks saved forecasts against the values that have arrived since."""

import uuid

import pandas as pd
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ml import anomaly_detection, forecasting, prediction, segmentation
from app.models.dataset import Dataset
from app.models.ml_model import MLModel

MAX_ANOMALIES_KEPT = 100


class ModelInputError(ValueError):
    """Bad columns or not enough data: the run can't be made."""


def run_model(kind: str, df: pd.DataFrame, params: dict) -> tuple[dict, dict, str, str, str]:
    """Runs a model the same way the ML endpoints do. Returns
    (result, metrics, method, target, default_name)."""
    try:
        if kind == "forecast":
            result = forecasting.forecast(
                df, params["date_column"], params["metric_column"], params["periods_ahead"], params["method"]
            )
            ev = result["evaluation"]
            metrics = {
                "rolling_mae": ev["rolling_mae"],
                "rolling_mape_percent": ev["rolling_mape_percent"],
                "rolling_periods": ev["rolling_periods"],
                "backtest_mae": ev["backtest_mae"],
                "history_periods": len(result["history"]),
                "periods_ahead": params["periods_ahead"],
            }
            return result, metrics, params["method"], params["metric_column"], f"{params['metric_column']} forecast"
        if kind == "anomaly":
            result = anomaly_detection.detect_anomalies(df, params["columns"], params["contamination"])
            result["anomalies"] = result["anomalies"][:MAX_ANOMALIES_KEPT]
            metrics = {
                "anomaly_count": result["anomaly_count"],
                "rows_evaluated": result["rows_evaluated"],
                "anomaly_rate_percent": round(result["anomaly_count"] / max(result["rows_evaluated"], 1) * 100, 2),
            }
            columns = sorted(params["columns"])
            return result, metrics, "local_outlier_factor", ",".join(columns), f"Unusual rows in {', '.join(columns)}"
        if kind == "segmentation":
            result = segmentation.segment(df, params["columns"], params["n_clusters"])
            # Per-row assignments can be as large as the dataset: keep the profiles only.
            result.pop("row_cluster_assignments", None)
            metrics = {
                "silhouette_score": result["silhouette_score"],
                "n_clusters": result["n_clusters"],
                "rows_segmented": result["rows_segmented"],
            }
            columns = sorted(params["columns"])
            return result, metrics, "kmeans", ",".join(columns), f"{params['n_clusters']} segments by {', '.join(columns)}"
        if kind == "prediction":
            trained = prediction.train(
                df, params["target_column"], params["feature_columns"] or None, params["method"], params["positive_class"]
            )
            result = trained.result
            keys = ("accuracy", "f1", "roc_auc", "precision", "recall") if result["task"] == "classification" else ("mae", "rmse", "r2")
            metrics = {
                "task": result["task"],
                **{k: result["metrics"].get(k) for k in keys},
                "baseline": result["baseline_metrics"].get("accuracy" if result["task"] == "classification" else "mae"),
                "test_rows": result["test_rows"],
            }
            return result, metrics, result["method"], params["target_column"], f"Predict {params['target_column']}"
    except (
        prediction.InvalidColumnError,
        prediction.InsufficientDataError,
        forecasting.InvalidColumnError,
        forecasting.InsufficientDataError,
        anomaly_detection.InvalidColumnError,
        anomaly_detection.InsufficientDataError,
        segmentation.InvalidColumnError,
        segmentation.InsufficientDataError,
    ) as exc:
        raise ModelInputError(str(exc)) from exc
    raise ModelInputError(f"Unknown model kind '{kind}'")


class MLModelService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def save(
        self,
        organization_id: uuid.UUID,
        user_id: uuid.UUID,
        dataset: Dataset,
        df: pd.DataFrame,
        kind: str,
        params: dict,
        name: str | None,
        note: str,
    ) -> MLModel:
        # Training can take a moment (prediction models): off the event loop.
        result, metrics, method, target, default_name = await run_in_threadpool(run_model, kind, df, params)
        latest = await self.session.scalar(
            select(func.max(MLModel.version)).where(
                MLModel.organization_id == organization_id,
                MLModel.dataset_id == dataset.id,
                MLModel.kind == kind,
                MLModel.target == target,
            )
        )
        model = MLModel(
            organization_id=organization_id,
            dataset_id=dataset.id,
            created_by_user_id=user_id,
            kind=kind,
            name=(name or default_name)[:120],
            target=target[:500],
            version=(latest or 0) + 1,
            method=method,
            parameters=params,
            metrics=metrics,
            result=result,
            dataset_rows=int(len(df)),
            note=note,
        )
        self.session.add(model)
        await self.session.commit()
        return model

    async def get(self, model_id: uuid.UUID, organization_id: uuid.UUID) -> MLModel | None:
        return await self.session.scalar(
            select(MLModel).where(MLModel.id == model_id, MLModel.organization_id == organization_id)
        )

    async def list(
        self, organization_id: uuid.UUID, dataset_id: uuid.UUID | None = None, kind: str | None = None
    ) -> list[MLModel]:
        stmt = select(MLModel).where(MLModel.organization_id == organization_id)
        if dataset_id is not None:
            stmt = stmt.where(MLModel.dataset_id == dataset_id)
        if kind is not None:
            stmt = stmt.where(MLModel.kind == kind)
        stmt = stmt.order_by(MLModel.created_at.desc()).limit(200)
        return list((await self.session.execute(stmt)).scalars())


def forecast_accuracy(model: MLModel, df: pd.DataFrame, against: Dataset) -> dict:
    """Compares a saved forecast with actual values in `against`. A forecast
    period counts as observed once that dataset has rows in it."""
    params = model.parameters
    try:
        series = forecasting._aggregate_by_period(df, params["date_column"], params["metric_column"])
    except forecasting.InvalidColumnError as exc:
        raise ModelInputError(str(exc)) from exc
    actual_by_period = {str(p): float(v) for p, v in series.items()}
    points, errors, percent_errors = [], [], []
    for point in model.result.get("forecast", []):
        actual = actual_by_period.get(point["period"])
        entry = {"period": point["period"], "predicted": point["value"], "actual": actual}
        if actual is not None:
            error = point["value"] - actual
            entry["error"] = round(error, 4)
            entry["within_interval"] = (
                point.get("lower_bound") is not None and point["lower_bound"] <= actual <= point["upper_bound"]
            )
            errors.append(abs(error))
            if actual != 0:
                percent_errors.append(abs(error) / abs(actual) * 100)
        points.append(entry)
    observed = len(errors)
    return {
        "model_id": str(model.id),
        "against_dataset_id": str(against.id),
        "against_dataset_name": against.name,
        "periods_forecast": len(points),
        "periods_observed": observed,
        "mae": round(sum(errors) / observed, 4) if observed else None,
        "mape_percent": round(sum(percent_errors) / len(percent_errors), 2) if percent_errors else None,
        "points": points,
        "expected_mae": model.metrics.get("rolling_mae"),
        "note": (
            f"{against.name} has no data for the forecast periods yet. Upload newer data and check against it."
            if observed == 0
            else "A period still in progress counts as observed, so its actual may still grow."
        ),
    }
