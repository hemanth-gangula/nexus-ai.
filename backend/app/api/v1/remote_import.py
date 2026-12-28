"""Import a dataset from a PostgreSQL query or a web API.

Each source has a preview (columns and first rows, nothing saved) and an
import (a dataset, through the same pipeline as an upload). The connecting
and its safety rules are in `app/ingestion/remote_sources.py`.
"""

import json
import math

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.database import get_db
from app.ingestion.remote_sources import (
    PREVIEW_ROWS,
    RemoteImportError,
    fetch_api_frame,
    postgres_target,
    run_postgres_query,
)
from app.models.dataset import DatasetSourceType
from app.models.membership import OrgRole
from app.models.user import User
from app.schemas.ingestion import (
    ApiImportRequest,
    DatabaseImportRequest,
    DatasetOut,
    ImportRecordOut,
    ImportResultOut,
    RemotePreviewOut,
)
from app.security.rate_limit import limiter
from app.security.rbac import require_org_role
from app.services.audit_service import AuditAction, AuditService, RequestMeta, get_request_meta
from app.services.ingestion_service import IngestionService

router = APIRouter(prefix="/ingestion/import", tags=["ingestion"])
IMPORT_LIMIT = "20/minute"  # each call connects to an outside server


def _problem(exc: RemoteImportError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))


def _preview(frame: pd.DataFrame, source: str, total_rows: int | None) -> RemotePreviewOut:
    head = frame.head(PREVIEW_ROWS)
    # JSON has no NaN, and dates go out as text.
    rows = json.loads(head.to_json(orient="records", date_format="iso", default_handler=str))
    for row in rows:
        for key, value in row.items():
            if isinstance(value, float) and not math.isfinite(value):
                row[key] = None
    return RemotePreviewOut(source=source, columns=[str(c) for c in frame.columns], rows=rows, total_rows=total_rows)


def _target(body: DatabaseImportRequest):
    c = body.connection
    return postgres_target(c.connection_url, c.host, c.port, c.database, c.username, c.password, c.sslmode)


@router.post("/database/preview", response_model=RemotePreviewOut)
@limiter.limit(IMPORT_LIMIT)
async def preview_database_import(
    request: Request,
    body: DatabaseImportRequest,
    current_user: User = Depends(get_current_user),
):
    require_org_role(current_user, body.organization_id, OrgRole.ANALYST)
    try:
        target = _target(body)
        frame = await run_in_threadpool(
            run_postgres_query, target, body.query, get_settings().import_max_rows, True
        )
    except RemoteImportError as exc:
        raise _problem(exc) from None
    return _preview(frame, target.label, None)


@router.post("/database", response_model=ImportResultOut, status_code=status.HTTP_201_CREATED)
@limiter.limit(IMPORT_LIMIT)
async def import_from_database(
    request: Request,
    body: DatabaseImportRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, body.organization_id, OrgRole.ANALYST)
    try:
        target = _target(body)
        frame = await run_in_threadpool(run_postgres_query, target, body.query, get_settings().import_max_rows)
    except RemoteImportError as exc:
        raise _problem(exc) from None
    name = (body.dataset_name or "").strip() or f"{target.dbname} query"
    result = await _store(
        session, current_user, meta, body.organization_id, frame, name, DatasetSourceType.POSTGRES, target.label,
        {"source": "postgres", "host": target.host, "database": target.dbname, "query": body.query[:2000]},
    )
    return result


@router.post("/api/preview", response_model=RemotePreviewOut)
@limiter.limit(IMPORT_LIMIT)
async def preview_api_import(
    request: Request,
    body: ApiImportRequest,
    current_user: User = Depends(get_current_user),
):
    require_org_role(current_user, body.organization_id, OrgRole.ANALYST)
    frame, label = await _fetch_api(body)
    return _preview(frame, label, len(frame))


@router.post("/api", response_model=ImportResultOut, status_code=status.HTTP_201_CREATED)
@limiter.limit(IMPORT_LIMIT)
async def import_from_api(
    request: Request,
    body: ApiImportRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, body.organization_id, OrgRole.ANALYST)
    frame, label = await _fetch_api(body)
    name = (body.dataset_name or "").strip() or label.rstrip("/").rsplit("/", 1)[-1] or label
    # The address only up to its path: query strings often carry keys.
    return await _store(
        session, current_user, meta, body.organization_id, frame, name, DatasetSourceType.API, label,
        {"source": "api", "address": label},
    )


async def _fetch_api(body: ApiImportRequest) -> tuple[pd.DataFrame, str]:
    settings = get_settings()
    try:
        return await run_in_threadpool(
            fetch_api_frame,
            body.url,
            body.header_name,
            body.header_value,
            body.records_path,
            settings.max_upload_size_mb * 1024 * 1024,
            settings.import_max_rows,
        )
    except RemoteImportError as exc:
        raise _problem(exc) from None


async def _store(session, current_user, meta, organization_id, frame, name, source_type, label, audit_details):
    dataset, record = await IngestionService(session).import_frame(
        organization_id=organization_id,
        uploaded_by_user_id=current_user.id,
        frame=frame,
        dataset_name=name,
        source_type=source_type,
        source_label=label,
    )
    if dataset is not None:
        await AuditService(session).record_and_commit(
            organization_id, AuditAction.DATASET_IMPORTED, current_user, "dataset", dataset.id,
            {"name": dataset.name, "rows": dataset.row_count, **audit_details}, meta,
        )
    return ImportResultOut(
        dataset=DatasetOut.model_validate(dataset) if dataset else None,
        import_record=ImportRecordOut.model_validate(record),
        error_report=record.error_report,
    )
