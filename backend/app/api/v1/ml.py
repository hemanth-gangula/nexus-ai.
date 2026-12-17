import uuid

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.ml.anomaly_detection import InsufficientDataError as AnomalyInsufficientDataError
from app.ml.anomaly_detection import InvalidColumnError as AnomalyInvalidColumnError
from app.ml.anomaly_detection import detect_anomalies
from app.ml.forecasting import InsufficientDataError as ForecastInsufficientDataError
from app.ml.forecasting import InvalidColumnError as ForecastInvalidColumnError
from app.ml.forecasting import forecast
from app.ml.segmentation import InsufficientDataError as SegmentationInsufficientDataError
from app.ml.segmentation import InvalidColumnError as SegmentationInvalidColumnError
from app.ml.segmentation import segment
from app.models.user import User
from app.repositories.dataset_repository import DatasetRepository
from app.schemas.ml import (
    AnomalyDetectionRequest,
    AnomalyDetectionResultOut,
    ForecastRequest,
    ForecastResultOut,
    SegmentationRequest,
    SegmentationResultOut,
)

router = APIRouter(prefix="/ml", tags=["ml"])


def _require_membership(current_user: User, organization_id: uuid.UUID):
    if not any(m.organization_id == organization_id for m in current_user.memberships):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You are not a member of this organization"
        )


async def _load_dataset_df(session: AsyncSession, dataset_id: uuid.UUID, organization_id: uuid.UUID) -> pd.DataFrame:
    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    return (
        pd.read_csv(dataset.storage_path)
        if dataset.source_type.value == "csv"
        else pd.read_excel(dataset.storage_path)
    )


@router.post("/datasets/{dataset_id}/forecast", response_model=ForecastResultOut)
async def forecast_dataset(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: ForecastRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    _require_membership(current_user, organization_id)
    df = await _load_dataset_df(session, dataset_id, organization_id)
    try:
        return forecast(df, body.date_column, body.metric_column, body.periods_ahead)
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
    _require_membership(current_user, organization_id)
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
    _require_membership(current_user, organization_id)
    df = await _load_dataset_df(session, dataset_id, organization_id)
    try:
        result = segment(df, body.columns, body.n_clusters)
    except SegmentationInvalidColumnError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except SegmentationInsufficientDataError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    result["row_cluster_assignments"] = {str(k): v for k, v in result["row_cluster_assignments"].items()}
    return result
