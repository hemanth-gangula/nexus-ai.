import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.models.membership import OrgRole
from app.models.user import User
from app.repositories.dataset_repository import DatasetRepository
from app.ingestion.parsers import FileParseError, describe_excel_sheets
from app.schemas.ingestion import DatasetOut, DatasetPreviewOut, ExcelSheetOut, ImportRecordOut, ImportResultOut
from app.services.ingestion_service import IngestionService
from app.security.rbac import require_org_role
from app.services.audit_service import AuditAction, AuditService, RequestMeta, get_request_meta

router = APIRouter(prefix="/ingestion", tags=["ingestion"])
settings = get_settings()


@router.post("/upload", response_model=ImportResultOut, status_code=status.HTTP_201_CREATED)
async def upload_dataset(
    organization_id: uuid.UUID = Form(...),
    dataset_name: str | None = Form(None),
    sheet_name: str | None = Form(None),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, organization_id, OrgRole.ANALYST)

    raw_bytes = await file.read()
    max_bytes = settings.max_upload_size_mb * 1024 * 1024
    if len(raw_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds the {settings.max_upload_size_mb}MB upload limit",
        )

    service = IngestionService(session)
    dataset, record = await service.import_file(
        organization_id=organization_id,
        uploaded_by_user_id=current_user.id,
        filename=file.filename or "upload",
        raw_bytes=raw_bytes,
        dataset_name=dataset_name,
        sheet_name=sheet_name,
    )

    if dataset is not None:
        await AuditService(session).record_and_commit(
            organization_id, AuditAction.DATASET_UPLOADED, current_user, "dataset", dataset.id,
            {"name": dataset.name, "filename": file.filename, "rows": dataset.row_count}, meta,
        )
    return ImportResultOut(
        dataset=DatasetOut.model_validate(dataset) if dataset else None,
        import_record=ImportRecordOut.model_validate(record),
        error_report=record.error_report,
    )


@router.post("/sheets", response_model=list[ExcelSheetOut])
async def list_workbook_sheets(
    organization_id: uuid.UUID = Form(...),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
):
    """The sheets of an Excel file, with their sizes, so the person can choose one
    before uploading. Nothing is stored."""
    require_org_role(current_user, organization_id, OrgRole.ANALYST)
    if not (file.filename or "").lower().endswith((".xlsx", ".xls")):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Only Excel files (.xlsx, .xls) have sheets")
    raw_bytes = await file.read()
    if len(raw_bytes) > settings.max_upload_size_mb * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds the {settings.max_upload_size_mb}MB upload limit",
        )
    try:
        return await run_in_threadpool(describe_excel_sheets, raw_bytes)
    except FileParseError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc


@router.get("/datasets", response_model=list[DatasetOut])
async def list_datasets(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    datasets = await DatasetRepository(session).list_for_org(organization_id)
    return [DatasetOut.model_validate(d) for d in datasets]


@router.get("/datasets/{dataset_id}", response_model=DatasetOut)
async def get_dataset(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    return DatasetOut.model_validate(dataset)


@router.get("/datasets/{dataset_id}/preview", response_model=DatasetPreviewOut)
async def preview_dataset(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")

    service = IngestionService(session)
    preview = await service.preview(dataset)
    return DatasetPreviewOut(**preview)


@router.get("/history", response_model=list[ImportRecordOut])
async def import_history(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    records = await DatasetRepository(session).list_import_history_for_org(organization_id)
    return [ImportRecordOut.model_validate(r) for r in records]
