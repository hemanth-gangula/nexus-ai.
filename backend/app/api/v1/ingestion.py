import re
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.models.membership import OrgRole
from app.models.user import User
from app.repositories.dataset_repository import DatasetRepository
from app.ingestion.loading import load_dataset_frame
from app.ingestion.parsers import FileParseError, describe_excel_sheets
from app.ingestion.problem_report import build_problem_csv
from app.schemas.ingestion import (
    DatasetDeletionImpactOut,
    DatasetOut,
    DatasetPreviewOut,
    DuplicateCheckRequest,
    DuplicateDatasetOut,
    ExcelSheetOut,
    ImportRecordOut,
    ImportResultOut,
)
from app.services.dataset_deletion_service import DatasetDeletionService, DatasetInUseError
from app.services.ingestion_service import IngestionService
from app.security.rbac import require_org_role, role_at_least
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

    duplicates = []
    if dataset is not None:
        await AuditService(session).record_and_commit(
            organization_id, AuditAction.DATASET_UPLOADED, current_user, "dataset", dataset.id,
            {"name": dataset.name, "filename": file.filename, "rows": dataset.row_count}, meta,
        )
        # Said after the fact too, for API clients that don't check first.
        duplicates = _duplicates_out(
            await service.find_duplicates(
                organization_id, dataset.content_sha256, sheet_name=dataset.sheet_name, exclude_id=dataset.id
            )
        )
    return ImportResultOut(
        dataset=DatasetOut.model_validate(dataset) if dataset else None,
        import_record=ImportRecordOut.model_validate(record),
        error_report=record.error_report,
        duplicates=duplicates,
    )


def _duplicates_out(found) -> list[DuplicateDatasetOut]:
    return [
        DuplicateDatasetOut(
            id=d.id, name=d.name, sheet_name=d.sheet_name, row_count=d.row_count,
            created_at=d.created_at, uploaded_by=uploader,
        )
        for d, uploader in found
    ]


@router.post("/duplicates", response_model=list[DuplicateDatasetOut])
async def find_duplicate_uploads(
    body: DuplicateCheckRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """Before uploading: datasets already made from a file with this SHA-256
    (and, for a workbook, this sheet). The browser fingerprints the file, so
    a large file isn't sent twice. Analyst+, like uploading."""
    require_org_role(current_user, body.organization_id, OrgRole.ANALYST)
    found = await IngestionService(session).find_duplicates(
        body.organization_id, body.sha256, size=body.size, sheet_name=body.sheet_name
    )
    return _duplicates_out(found)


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


def _may_delete(current_user: User, membership, dataset) -> bool:
    """Admins may delete any dataset; analysts the ones they uploaded."""
    if role_at_least(membership.role, OrgRole.ADMIN):
        return True
    return role_at_least(membership.role, OrgRole.ANALYST) and dataset.created_by_user_id == current_user.id


@router.get("/datasets/{dataset_id}/deletion-impact", response_model=DatasetDeletionImpactOut)
async def dataset_deletion_impact(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """What deleting the dataset would take with it, to show before confirming."""
    membership = require_org_role(current_user, organization_id, OrgRole.VIEWER)
    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    impact = await DatasetDeletionService(session).impact(dataset)
    return DatasetDeletionImpactOut(**impact.__dict__, can_delete=_may_delete(current_user, membership, dataset))


@router.delete("/datasets/{dataset_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_dataset(
    dataset_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    membership = require_org_role(current_user, organization_id, OrgRole.ANALYST)
    dataset = await DatasetRepository(session).get_by_id_for_org(dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    if not _may_delete(current_user, membership, dataset):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an admin or the person who uploaded this dataset can delete it",
        )
    name, rows = dataset.name, dataset.row_count
    try:
        impact = await DatasetDeletionService(session).delete(dataset)
    except DatasetInUseError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    details = {k: v for k, v in impact.__dict__.items() if k != "derived_datasets"}
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.DATASET_DELETED, current_user, "dataset", dataset_id,
        {"name": name, "rows": rows, **details}, meta,
    )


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


@router.get("/history/{record_id}/problems")
async def download_import_problems(
    record_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    """The rows an upload flagged (duplicates, empty rows, a file that couldn't
    be read), as a CSV: row in the file, column, problem, and the row's values."""
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    repo = DatasetRepository(session)
    record = await repo.get_import_record_for_org(record_id, organization_id)
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Import not found")
    df = None
    if record.dataset_id:
        dataset = await repo.get_by_id_for_org(record.dataset_id, organization_id)
        if dataset is not None:
            try:
                # Raw: the report's row numbers point into the original file.
                df = await run_in_threadpool(load_dataset_frame, dataset, True)
            except (OSError, ValueError):
                df = None  # file gone or unreadable: the report still lists the problems
    body = await run_in_threadpool(build_problem_csv, record.error_report, df)
    # Header values must be plain ASCII: anything else in the name becomes "_".
    stem = re.sub(r"[^A-Za-z0-9._ -]", "_", record.filename.rsplit(".", 1)[0]) or "import"
    return Response(
        content="\ufeff" + body,  # BOM so Excel opens accented text correctly
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{stem}-problems.csv"'},
    )

