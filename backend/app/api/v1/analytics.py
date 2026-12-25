import uuid

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.analytics.charts import InvalidChartRequestError, UnsupportedChartTypeError, build_chart
from app.analytics.descriptive import correlation_matrix, descriptive_stats
from app.analytics.kpi import InvalidMetricColumnError, compute_kpi, period_over_period_contributors
from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.user import User
from app.repositories.dataset_repository import DatasetRepository
from app.schemas.analytics import ChartOut, ChartRequest, DatasetSummaryOut, KpiRequest, KpiResultOut
from app.models.membership import OrgRole
from app.security.rbac import require_org_role

router = APIRouter(prefix="/analytics", tags=["analytics"])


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
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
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
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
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
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    df = await _load_dataset_df(session, dataset_id, organization_id)

    try:
        # Plotly is synchronous and can be slow (big datasets, or the first
        # figure in a process), so it runs on a worker thread: on the event
        # loop it froze every other request too (BUG_FIX_LOG #20).
        figure = await run_in_threadpool(
            build_chart, df, body.chart_type, x=body.x, y=body.y, color=body.color, nbins=body.nbins, agg=body.agg
        )
    except UnsupportedChartTypeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    except InvalidChartRequestError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    return ChartOut(figure=figure)
