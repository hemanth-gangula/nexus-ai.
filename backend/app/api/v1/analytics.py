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
from app.schemas.analytics import (
    ChartOut,
    ChartRequest,
    DatasetSummaryOut,
    KpiRequest,
    KpiResultOut,
    SaveAnalysisRequest,
    SavedAnalysesOut,
    SavedAnalysisOut,
    UpdateAnalysisRequest,
)
from app.models.membership import OrgRole
from app.models.saved_analysis import SavedAnalysis
from app.security.rbac import require_org_role, role_at_least
from app.services.audit_service import AuditAction, AuditService, RequestMeta, get_request_meta
from app.services.saved_analysis_service import AnalysisInputError, DuplicateAnalysisNameError, SavedAnalysisService
from app.ingestion.loading import load_dataset_frame

router = APIRouter(prefix="/analytics", tags=["analytics"])


async def _load_dataset_df(session: AsyncSession, dataset_id: uuid.UUID, organization_id: uuid.UUID) -> pd.DataFrame:
    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    return load_dataset_frame(dataset)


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


# --- Saved analyses ---------------------------------------------------------


def may_edit_analysis(current_user: User, membership, analysis: SavedAnalysis) -> bool:
    """Whoever saved it (still an analyst or above), or an admin."""
    if role_at_least(membership.role, OrgRole.ADMIN):
        return True
    return role_at_least(membership.role, OrgRole.ANALYST) and analysis.created_by_user_id == current_user.id


def analysis_out(
    analysis: SavedAnalysis, dataset_name: str, user_name: str | None, can_edit: bool, dashboards: int = 0
) -> SavedAnalysisOut:
    return SavedAnalysisOut(
        id=analysis.id,
        dataset_id=analysis.dataset_id,
        dataset_name=dataset_name,
        name=analysis.name,
        note=analysis.note,
        kind=analysis.kind,
        settings=analysis.settings,
        created_by_user_id=analysis.created_by_user_id,
        created_by_name=user_name,
        created_at=analysis.created_at,
        updated_at=analysis.updated_at,
        can_edit=can_edit,
        dashboards=dashboards,
    )


@router.get("/datasets/{dataset_id}/saved", response_model=SavedAnalysesOut)
async def list_saved_analyses(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """This dataset's saved analyses, and those saved on other datasets that
    use only columns this one has too (so they can be run here)."""
    membership = require_org_role(current_user, organization_id, OrgRole.VIEWER)
    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    service = SavedAnalysisService(session)
    own, others = await service.for_dataset(organization_id, dataset)
    counts = await service.dashboard_counts([a.id for a, _, _ in own + others])

    def out(entry):
        a, d, u = entry
        return analysis_out(a, d, u, may_edit_analysis(current_user, membership, a), counts.get(a.id, 0))

    return SavedAnalysesOut(saved=[out(e) for e in own], from_other_datasets=[out(e) for e in others])


@router.get("/saved", response_model=list[SavedAnalysisOut])
async def list_all_saved_analyses(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Every saved analysis in the organization (for adding to a dashboard)."""
    membership = require_org_role(current_user, organization_id, OrgRole.VIEWER)
    service = SavedAnalysisService(session)
    entries = await service.all_for_org(organization_id)
    counts = await service.dashboard_counts([a.id for a, _, _ in entries])
    return [
        analysis_out(a, d, u, may_edit_analysis(current_user, membership, a), counts.get(a.id, 0)) for a, d, u in entries
    ]


@router.post("/datasets/{dataset_id}/saved", response_model=SavedAnalysisOut, status_code=status.HTTP_201_CREATED)
async def save_analysis(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: SaveAnalysisRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    """Runs the KPI or chart once on the server, so a broken one is never
    saved, then keeps its settings under the name given."""
    require_org_role(current_user, organization_id, OrgRole.ANALYST)
    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    df = load_dataset_frame(dataset)
    try:
        analysis = await SavedAnalysisService(session).save(
            organization_id, current_user.id, dataset, df, body.kind, body.settings, body.name, body.note
        )
    except DuplicateAnalysisNameError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except AnalysisInputError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.ANALYSIS_SAVED, current_user, "saved_analysis", analysis.id,
        {"dataset_id": str(dataset_id), "kind": analysis.kind, "name": analysis.name}, meta,
    )
    return analysis_out(analysis, dataset.name, current_user.full_name, True)


async def _get_editable(
    session: AsyncSession, analysis_id: uuid.UUID, organization_id: uuid.UUID, current_user: User
) -> SavedAnalysis:
    membership = require_org_role(current_user, organization_id, OrgRole.ANALYST)
    analysis = await SavedAnalysisService(session).get(analysis_id, organization_id)
    if analysis is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved analysis not found")
    if not may_edit_analysis(current_user, membership, analysis):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the person who saved this analysis, or an admin, can change it",
        )
    return analysis


@router.patch("/saved/{analysis_id}", response_model=SavedAnalysisOut)
async def update_saved_analysis(
    analysis_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: UpdateAnalysisRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    analysis = await _get_editable(session, analysis_id, organization_id, current_user)
    old_name = analysis.name
    try:
        analysis = await SavedAnalysisService(session).rename(analysis, body.name, body.note)
    except DuplicateAnalysisNameError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except AnalysisInputError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.ANALYSIS_RENAMED, current_user, "saved_analysis", analysis.id,
        {"from": old_name, "to": analysis.name}, meta,
    )
    dataset = await DatasetRepository(session).get_by_id_for_org(analysis.dataset_id, organization_id)
    owner = await session.get(User, analysis.created_by_user_id)
    return analysis_out(analysis, dataset.name if dataset else "", owner.full_name if owner else None, True)


@router.delete("/saved/{analysis_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_saved_analysis(
    analysis_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    analysis = await _get_editable(session, analysis_id, organization_id, current_user)
    details = {"dataset_id": str(analysis.dataset_id), "kind": analysis.kind, "name": analysis.name}
    await SavedAnalysisService(session).delete(analysis)
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.ANALYSIS_DELETED, current_user, "saved_analysis", analysis_id, details, meta
    )
