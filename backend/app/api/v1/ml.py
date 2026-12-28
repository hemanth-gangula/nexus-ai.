import re
import uuid

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.ml.anomaly_detection import InsufficientDataError as AnomalyInsufficientDataError
from app.ml.anomaly_detection import InvalidColumnError as AnomalyInvalidColumnError
from app.ml.anomaly_detection import detect_anomalies
from app.ml.forecasting import InsufficientDataError as ForecastInsufficientDataError
from app.ml.forecasting import InvalidColumnError as ForecastInvalidColumnError
from app.ml.forecasting import compare_methods, forecast
from app.ml.segmentation import InsufficientDataError as SegmentationInsufficientDataError
from app.ml.segmentation import InvalidColumnError as SegmentationInvalidColumnError
from app.ml.segmentation import segment
from app.ml import prediction
from app.models.user import User
from app.repositories.dataset_repository import DatasetRepository
from app.schemas.ml import (
    AnomalyDetectionRequest,
    AnomalyDetectionResultOut,
    ForecastAccuracyOut,
    ForecastCompareOut,
    ForecastCompareRequest,
    ForecastRequest,
    ForecastResultOut,
    MLModelOut,
    MLModelSummaryOut,
    PredictionDownloadRequest,
    PredictionRequest,
    PredictionResultOut,
    SaveModelRequest,
    SegmentationRequest,
    SegmentationResultOut,
    UpdateModelRequest,
)
from app.services.audit_service import AuditAction, AuditService, RequestMeta, get_request_meta
from app.services.ml_model_service import MLModelService, ModelInputError, forecast_accuracy
from app.models.membership import OrgRole
from app.security.rbac import require_org_role
from app.ingestion.loading import load_dataset_frame

router = APIRouter(prefix="/ml", tags=["ml"])


async def _load_dataset(session: AsyncSession, dataset_id: uuid.UUID, organization_id: uuid.UUID):
    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    df = load_dataset_frame(dataset)
    return dataset, df


async def _load_dataset_df(session: AsyncSession, dataset_id: uuid.UUID, organization_id: uuid.UUID) -> pd.DataFrame:
    return (await _load_dataset(session, dataset_id, organization_id))[1]


@router.post("/datasets/{dataset_id}/forecast", response_model=ForecastResultOut)
async def forecast_dataset(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: ForecastRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    df = await _load_dataset_df(session, dataset_id, organization_id)
    try:
        return forecast(df, body.date_column, body.metric_column, body.periods_ahead, body.method)
    except ForecastInvalidColumnError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except ForecastInsufficientDataError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/datasets/{dataset_id}/anomalies", response_model=AnomalyDetectionResultOut)
async def detect_dataset_anomalies(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: AnomalyDetectionRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    df = await _load_dataset_df(session, dataset_id, organization_id)
    try:
        return detect_anomalies(df, body.columns, body.contamination)
    except AnomalyInvalidColumnError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except AnomalyInsufficientDataError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/datasets/{dataset_id}/segments", response_model=SegmentationResultOut)
async def segment_dataset(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: SegmentationRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    df = await _load_dataset_df(session, dataset_id, organization_id)
    try:
        result = segment(df, body.columns, body.n_clusters)
    except SegmentationInvalidColumnError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except SegmentationInsufficientDataError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    result["row_cluster_assignments"] = {str(k): v for k, v in result["row_cluster_assignments"].items()}
    return result


@router.post("/datasets/{dataset_id}/forecast/compare", response_model=ForecastCompareOut)
async def compare_forecast_methods(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: ForecastCompareRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Scores every forecasting method on the same held-out periods."""
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    df = await _load_dataset_df(session, dataset_id, organization_id)
    try:
        return compare_methods(df, body.date_column, body.metric_column)
    except (ForecastInvalidColumnError, ForecastInsufficientDataError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


def _train(df: pd.DataFrame, body: PredictionRequest) -> prediction.TrainedModel:
    return prediction.train(df, body.target_column, body.feature_columns or None, body.method, body.positive_class)


@router.post("/datasets/{dataset_id}/predict", response_model=PredictionResultOut)
async def predict_dataset(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: PredictionRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Trains on 75% of the rows, scores on the rest against a baseline, and
    says which columns matter. Nothing is stored (save it to the registry)."""
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    df = await _load_dataset_df(session, dataset_id, organization_id)
    try:
        return (await run_in_threadpool(_train, df, body)).result
    except (prediction.InvalidColumnError, prediction.InsufficientDataError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/datasets/{dataset_id}/predict/download")
async def download_predictions(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: PredictionDownloadRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Every row with its prediction, as a CSV: this dataset's rows, or another
    dataset's (for example current customers) scored by the model trained here."""
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    dataset, df = await _load_dataset(session, dataset_id, organization_id)
    target_name, target_df = dataset.name, df
    if body.apply_to_dataset_id is not None and body.apply_to_dataset_id != dataset_id:
        other, target_df = await _load_dataset(session, body.apply_to_dataset_id, organization_id)
        target_name = other.name
    try:
        trained = await run_in_threadpool(_train, df, body)
    except (prediction.InvalidColumnError, prediction.InsufficientDataError) as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    missing = [c for c in trained.features.used if c not in target_df.columns]
    if missing:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"{target_name} doesn't have the columns the model uses: {', '.join(missing)}",
        )
    scored = await run_in_threadpool(prediction.predict_rows, trained, target_df)
    stem = re.sub(r"[^A-Za-z0-9._ -]", "_", target_name.rsplit(".", 1)[0]) or "dataset"
    return Response(
        content="\ufeff" + scored.to_csv(index=False),  # BOM so Excel opens accented text correctly
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{stem}-predictions.csv"'},
    )


# Model registry

_PARAMETER_MODELS = {
    "prediction": PredictionRequest,
    "forecast": ForecastRequest,
    "anomaly": AnomalyDetectionRequest,
    "segmentation": SegmentationRequest,
}


@router.post("/datasets/{dataset_id}/models", response_model=MLModelOut, status_code=status.HTTP_201_CREATED)
async def save_model(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: SaveModelRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    """Re-runs the model on the server (so its numbers can't be supplied by
    the caller) and saves it as the next version."""
    require_org_role(current_user, organization_id, OrgRole.ANALYST)
    try:
        params = _PARAMETER_MODELS[body.kind].model_validate(body.parameters).model_dump()
    except ValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=exc.errors(include_url=False)) from exc
    dataset, df = await _load_dataset(session, dataset_id, organization_id)
    try:
        model = await MLModelService(session).save(
            organization_id, current_user.id, dataset, df, body.kind, params, body.name, body.note
        )
    except ModelInputError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.ML_MODEL_SAVED, current_user, "ml_model", model.id,
        {"dataset_id": str(dataset_id), "kind": model.kind, "version": model.version, "method": model.method}, meta,
    )
    return MLModelOut.model_validate(model)


@router.get("/models", response_model=list[MLModelSummaryOut])
async def list_models(
    organization_id: uuid.UUID,
    dataset_id: uuid.UUID | None = None,
    kind: str | None = None,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    models = await MLModelService(session).list(organization_id, dataset_id, kind)
    return [MLModelSummaryOut.model_validate(m) for m in models]


async def _get_model(session: AsyncSession, model_id: uuid.UUID, organization_id: uuid.UUID):
    model = await MLModelService(session).get(model_id, organization_id)
    if model is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Model not found")
    return model


@router.get("/models/{model_id}", response_model=MLModelOut)
async def get_model(
    model_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    return MLModelOut.model_validate(await _get_model(session, model_id, organization_id))


@router.patch("/models/{model_id}", response_model=MLModelSummaryOut)
async def update_model(
    model_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: UpdateModelRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.ANALYST)
    model = await _get_model(session, model_id, organization_id)
    if body.name is not None:
        model.name = body.name
    if body.note is not None:
        model.note = body.note
    await session.commit()
    return MLModelSummaryOut.model_validate(model)


@router.delete("/models/{model_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_model(
    model_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, organization_id, OrgRole.ANALYST)
    model = await _get_model(session, model_id, organization_id)
    details = {"kind": model.kind, "name": model.name, "version": model.version}
    await session.delete(model)
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.ML_MODEL_DELETED, current_user, "ml_model", model_id, details, meta
    )


@router.get("/models/{model_id}/accuracy", response_model=ForecastAccuracyOut)
async def model_accuracy(
    model_id: uuid.UUID,
    organization_id: uuid.UUID,
    against_dataset_id: uuid.UUID | None = None,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """How a saved forecast did against actual values. Datasets don't change
    after upload, so newer data arrives as another dataset: pass it as
    `against_dataset_id` (it needs the same date and metric columns)."""
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    model = await _get_model(session, model_id, organization_id)
    if model.kind != "forecast":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Only forecasts can be checked against actual values.")
    against, df = await _load_dataset(session, against_dataset_id or model.dataset_id, organization_id)
    try:
        return forecast_accuracy(model, df, against)
    except ModelInputError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

