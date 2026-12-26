import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.dataset import Dataset
from app.models.membership import OrgRole
from app.models.report_schedule import ReportSchedule
from app.models.user import User
from app.reporting.schedule_time import InvalidScheduleError, check_schedule
from app.repositories.dataset_repository import DatasetRepository
from app.schemas.report_schedules import ReportScheduleCreate, ReportScheduleOut, ReportScheduleUpdate
from app.security.rbac import require_org_role, role_at_least
from app.services.audit_service import AuditAction, AuditService, RequestMeta, get_request_meta
from app.services.report_schedule_service import (
    ReportScheduleNotFound,
    ReportScheduleService,
    _aware,
    schedule_description,
)

router = APIRouter(prefix="/report-schedules", tags=["reports"])


async def _out(session: AsyncSession, schedules: list[ReportSchedule]) -> list[ReportScheduleOut]:
    dataset_ids = {s.dataset_id for s in schedules}
    user_ids = {s.created_by_user_id for s in schedules}
    names = dict((await session.execute(select(Dataset.id, Dataset.name).where(Dataset.id.in_(dataset_ids)))).all()) if dataset_ids else {}
    emails = dict((await session.execute(select(User.id, User.email).where(User.id.in_(user_ids)))).all()) if user_ids else {}
    return [
        ReportScheduleOut(
            id=s.id, dataset_id=s.dataset_id, dataset_name=names.get(s.dataset_id),
            created_by_user_id=s.created_by_user_id, created_by_email=emails.get(s.created_by_user_id),
            format=s.format, parameters=s.parameters or {}, frequency=s.frequency, weekday=s.weekday,
            day_of_month=s.day_of_month, hour=s.hour, minute=s.minute, timezone=s.timezone,
            description=schedule_description(s), is_active=s.is_active, next_run_at=_aware(s.next_run_at),
            last_run_at=_aware(s.last_run_at), last_status=s.last_status, last_error=s.last_error,
            last_report_id=s.last_report_id, created_at=_aware(s.created_at),
        )
        for s in schedules
    ]


async def _manageable(session, current_user: User, organization_id: uuid.UUID, schedule_id: uuid.UUID) -> ReportSchedule:
    """The schedule, if this person may change it: its creator, or an admin."""
    membership = require_org_role(current_user, organization_id, OrgRole.ANALYST)
    try:
        schedule = await ReportScheduleService(session).get(organization_id, schedule_id)
    except ReportScheduleNotFound:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found") from None
    if schedule.created_by_user_id != current_user.id and not role_at_least(membership.role, OrgRole.ADMIN):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the person who created this schedule or an admin can change it")
    return schedule


@router.get("", response_model=list[ReportScheduleOut])
async def list_schedules(
    organization_id: uuid.UUID,
    dataset_id: uuid.UUID | None = None,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    schedules = await ReportScheduleService(session).list_for_org(organization_id)
    if dataset_id:
        schedules = [s for s in schedules if s.dataset_id == dataset_id]
    return await _out(session, schedules)


@router.post("", response_model=ReportScheduleOut, status_code=status.HTTP_201_CREATED)
async def create_schedule(
    organization_id: uuid.UUID,
    body: ReportScheduleCreate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, organization_id, OrgRole.ANALYST)
    dataset = await DatasetRepository(session).get_by_id_for_org(body.dataset_id, organization_id)
    if dataset is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dataset not found")
    names = {c.name for c in dataset.columns}
    for field in ("metric_column", "groupby_column", "date_column"):
        value = getattr(body, field)
        if value and value not in names:
            raise HTTPException(status_code=422, detail=f"Column '{value}' does not exist in this dataset")
    try:
        check_schedule(body.frequency, body.hour, body.minute, body.weekday, body.day_of_month, body.timezone)
    except InvalidScheduleError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None

    service = ReportScheduleService(session)
    schedule = service.create(
        organization_id, current_user.id, dataset.id,
        format=body.format.value,
        parameters={
            "metric_column": body.metric_column, "groupby_column": body.groupby_column,
            "date_column": body.date_column, "include_forecast": body.include_forecast,
        },
        frequency=body.frequency, hour=body.hour, minute=body.minute,
        weekday=body.weekday if body.frequency == "weekly" else None,
        day_of_month=body.day_of_month if body.frequency == "monthly" else None,
        timezone=body.timezone,
    )
    await session.flush()
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.REPORT_SCHEDULE_CREATED, current_user, "report_schedule", schedule.id,
        {"dataset_id": str(dataset.id), "format": body.format.value, "schedule": schedule_description(schedule)}, meta,
    )
    return (await _out(session, [schedule]))[0]


@router.patch("/{schedule_id}", response_model=ReportScheduleOut)
async def update_schedule(
    schedule_id: uuid.UUID,
    organization_id: uuid.UUID,
    body: ReportScheduleUpdate,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    schedule = await _manageable(session, current_user, organization_id, schedule_id)
    ReportScheduleService(session).set_active(schedule, body.is_active)
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.REPORT_SCHEDULE_UPDATED, current_user, "report_schedule", schedule.id,
        {"is_active": body.is_active}, meta,
    )
    return (await _out(session, [schedule]))[0]


@router.post("/{schedule_id}/run", response_model=ReportScheduleOut)
async def run_schedule_now(
    schedule_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    """Generates the report now, without changing when it next runs."""
    schedule = await _manageable(session, current_user, organization_id, schedule_id)
    outcome = await ReportScheduleService(session).run(schedule)
    schedule = await ReportScheduleService(session).get(organization_id, schedule_id)
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.REPORT_SCHEDULE_RUN, current_user, "report_schedule", schedule.id,
        {"outcome": outcome, "report_id": str(schedule.last_report_id) if outcome == "ok" else None}, meta,
    )
    return (await _out(session, [schedule]))[0]


@router.delete("/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_schedule(
    schedule_id: uuid.UUID,
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    schedule = await _manageable(session, current_user, organization_id, schedule_id)
    details = {"dataset_id": str(schedule.dataset_id), "schedule": schedule_description(schedule)}
    await session.delete(schedule)
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.REPORT_SCHEDULE_DELETED, current_user, "report_schedule", schedule_id, details, meta,
    )
