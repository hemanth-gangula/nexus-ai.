import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.ingestion.file_storage import ensure_local
from app.models.report import ReportFormat
from app.models.user import User
from app.repositories.dataset_repository import DatasetRepository
from app.repositories.report_repository import ReportRepository
from app.schemas.reports import GenerateReportRequest, ReportOut
from app.services.report_service import ReportService
from app.models.membership import OrgRole
from app.security.rbac import require_org_role
from app.services.audit_service import AuditAction, AuditService, RequestMeta, get_request_meta
from app.ingestion.loading import load_dataset_frame

router = APIRouter(prefix="/reports", tags=["reports"])

_MEDIA_TYPES = {
    ReportFormat.PDF: "application/pdf",
    ReportFormat.EXCEL: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ReportFormat.CSV: "text/csv",
    ReportFormat.JSON: "application/json",
}


@router.post("/datasets/{dataset_id}/generate", response_model=ReportOut, status_code=status.HTTP_201_CREATED)
async def generate_report(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: GenerateReportRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, organization_id, OrgRole.ANALYST)

    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    df = load_dataset_frame(dataset)
    columns = [{"name": c.name, "inferred_type": c.inferred_type} for c in dataset.columns]

    service = ReportService(session)
    report = await service.generate(
        organization_id,
        current_user.id,
        dataset_id,
        dataset.name,
        df,
        columns,
        body.format,
        body.metric_column,
        body.groupby_column,
        body.date_column,
        body.include_forecast,
    )
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.REPORT_GENERATED, current_user, "report", report.id,
        {"dataset_id": str(dataset_id), "format": body.format.value}, meta,
    )
    return ReportOut.model_validate(report)


@router.get("", response_model=list[ReportOut])
async def list_reports(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    reports = await ReportRepository(session).list_for_org(organization_id)
    return [ReportOut.model_validate(r) for r in reports]


@router.get("/{report_id}/download")
async def download_report(
    report_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    report = await ReportRepository(session).get_by_id_for_org(report_id, organization_id)
    if report is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")

    ensure_local(report.storage_path)
    path = Path(report.storage_path)
    if not path.exists():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report file is missing on disk")

    return FileResponse(
        path,
        media_type=_MEDIA_TYPES[report.format],
        filename=path.name,
    )
