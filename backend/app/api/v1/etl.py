import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.etl.transformations import InvalidTransformationError, joined_dataset_ids
from app.models.user import User
from app.repositories.dataset_repository import DatasetRepository
from app.repositories.transformation_repository import TransformationRepository
from app.schemas.etl import (
    ApplyRequest,
    ApplyResponseOut,
    PreviewRequest,
    PreviewResponseOut,
    TransformationHistoryOut,
)
from app.schemas.ingestion import DatasetOut
from app.services.etl_service import EtlService
from app.models.membership import OrgRole
from app.security.rbac import require_org_role
from app.services.audit_service import AuditAction, AuditService, RequestMeta, get_request_meta

router = APIRouter(prefix="/etl", tags=["etl"])


async def _get_dataset_or_404(session, dataset_id, organization_id):
    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    return dataset


@router.post("/datasets/{dataset_id}/preview", response_model=PreviewResponseOut)
async def preview_transformation(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: PreviewRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    dataset = await _get_dataset_or_404(session, dataset_id, organization_id)

    service = EtlService(session)
    steps = [s.model_dump() for s in body.steps]
    try:
        return service.preview(dataset, steps, body.preview_rows, await service.load_joined(organization_id, steps))
    except InvalidTransformationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.post("/datasets/{dataset_id}/apply", response_model=ApplyResponseOut, status_code=status.HTTP_201_CREATED)
async def apply_transformation(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: ApplyRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, organization_id, OrgRole.ANALYST)
    dataset = await _get_dataset_or_404(session, dataset_id, organization_id)

    service = EtlService(session)
    try:
        new_dataset, history = await service.apply(
            dataset,
            organization_id,
            current_user.id,
            [s.model_dump() for s in body.steps],
            body.new_dataset_name,
        )
    except InvalidTransformationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    await AuditService(session).record_and_commit(
        organization_id, AuditAction.TRANSFORMATION_APPLIED, current_user, "dataset", new_dataset.id,
        {
            "source_dataset_id": str(dataset_id),
            "steps": [s.type for s in body.steps],
            **({"joined_dataset_ids": ids} if (ids := joined_dataset_ids([s.model_dump() for s in body.steps])) else {}),
            "rows_before": history.row_count_before,
            "rows_after": history.row_count_after,
        }, meta,
    )
    return ApplyResponseOut(
        dataset=DatasetOut.model_validate(new_dataset),
        transformation_history_id=history.id,
        step_summaries=history.step_summaries,
    )


@router.get("/datasets/{dataset_id}/history", response_model=list[TransformationHistoryOut])
async def transformation_history(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    await _get_dataset_or_404(session, dataset_id, organization_id)
    records = await TransformationRepository(session).list_for_dataset(dataset_id, organization_id)
    return [TransformationHistoryOut.model_validate(r) for r in records]
