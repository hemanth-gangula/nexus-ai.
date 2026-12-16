import uuid

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.analytics.charts import InvalidChartRequestError, UnsupportedChartTypeError, build_chart
from app.analytics.descriptive import correlation_matrix, descriptive_stats
from app.analytics.kpi import InvalidMetricColumnError, compute_kpi, period_over_period_contributors
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.repositories.dataset_repository import DatasetRepository
from app.schemas.analytics import ChartOut, ChartRequest, DatasetSummaryOut, KpiRequest, KpiResultOut

router = APIRouter(prefix="/analytics", tags=["analytics"])


def _require_membership(current_user: User, organization_id: uuid.UUID):
    membership = next(
        (m for m in current_user.memberships if m.organization_id == organization_id), None
    )
    if membership is None:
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


@router.get("/datasets/{dataset_id}/summary", response_model=DatasetSummaryOut)
async def dataset_summary(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    _require_membership(current_user, organization_id)
    df = await _load_dataset_df(session, dataset_id, organization_id)
    return DatasetSummaryOut(
        dataset_id=str(dataset_id),
        descriptive_stats=descriptive_stats(df),
        correlation_matrix=correlation_matrix(df),
    )


@router.post("/datasets/{dataset_id}/kpi", response_model=KpiResultOut)
async def dataset_kpi(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: KpiRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    _require_membership(current_user, organization_id)
    df = await _load_dataset_df(session, dataset_id, organization_id)

    try:
        result = compute_kpi(df, body.metric_column, body.groupby_column, body.date_column)
        contributors = None
        if body.groupby_column and body.date_column:
            contributors = period_over_period_contributors(
                df, body.metric_column, body.groupby_column, body.date_column
            )
    except InvalidMetricColumnError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    return KpiResultOut(**result, top_contributors_to_change=contributors)


@router.post("/datasets/{dataset_id}/chart", response_model=ChartOut)
async def dataset_chart(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: ChartRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    _require_membership(current_user, organization_id)
    df = await _load_dataset_df(session, dataset_id, organization_id)

    try:
        figure = build_chart(df, body.chart_type, x=body.x, y=body.y, color=body.color, nbins=body.nbins)
    except UnsupportedChartTypeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except InvalidChartRequestError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    return ChartOut(figure=figure)
