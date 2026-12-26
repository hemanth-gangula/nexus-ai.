"""Scheduled reports: creating them and running the ones that are due."""

import asyncio
import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ingestion.loading import load_dataset_frame
from app.repositories.dataset_repository import DatasetRepository
from app.models.membership import Membership, OrgRole
from app.models.report import ReportFormat
from app.models.report_schedule import ReportSchedule
from app.reporting.schedule_time import describe, next_run_after
from app.security.rbac import role_at_least
from app.services.notification_service import NotificationService
from app.services.report_service import ReportService

logger = logging.getLogger("nexus.report_schedules")


class ReportScheduleNotFound(Exception):
    pass


def _aware(value: datetime | None) -> datetime | None:
    # SQLite (tests) hands back naive datetimes; they're UTC.
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def schedule_next_run(schedule: ReportSchedule, after: datetime) -> datetime:
    return next_run_after(
        after,
        frequency=schedule.frequency,
        hour=schedule.hour,
        minute=schedule.minute,
        weekday=schedule.weekday,
        day_of_month=schedule.day_of_month,
        timezone=schedule.timezone,
    )


def schedule_description(schedule: ReportSchedule) -> str:
    return describe(
        schedule.frequency, schedule.hour, schedule.minute, schedule.weekday, schedule.day_of_month, schedule.timezone
    )


class ReportScheduleService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def list_for_org(self, organization_id: uuid.UUID) -> list[ReportSchedule]:
        stmt = (
            select(ReportSchedule)
            .where(ReportSchedule.organization_id == organization_id)
            .order_by(ReportSchedule.created_at.desc())
        )
        return list((await self.session.execute(stmt)).scalars().all())

    async def get(self, organization_id: uuid.UUID, schedule_id: uuid.UUID) -> ReportSchedule:
        schedule = (
            await self.session.execute(
                select(ReportSchedule).where(
                    ReportSchedule.id == schedule_id, ReportSchedule.organization_id == organization_id
                )
            )
        ).scalar_one_or_none()
        if schedule is None:
            raise ReportScheduleNotFound
        return schedule

    def create(self, organization_id: uuid.UUID, user_id: uuid.UUID, dataset_id: uuid.UUID, **fields) -> ReportSchedule:
        schedule = ReportSchedule(
            organization_id=organization_id, created_by_user_id=user_id, dataset_id=dataset_id, is_active=True, **fields
        )
        schedule.next_run_at = schedule_next_run(schedule, datetime.now(UTC))
        self.session.add(schedule)
        return schedule

    def set_active(self, schedule: ReportSchedule, active: bool) -> None:
        schedule.is_active = active
        if active:
            # Resuming starts from now: missed runs aren't made up.
            schedule.next_run_at = schedule_next_run(schedule, datetime.now(UTC))

    async def run(self, schedule: ReportSchedule) -> str:
        """Generates the report now. Returns "ok", "failed" or "paused"; commits."""
        org_id, user_id = schedule.organization_id, schedule.created_by_user_id
        notifications = NotificationService(self.session)
        when = schedule_description(schedule)
        link = f"/dashboard/datasets/{schedule.dataset_id}/reports"

        # The report runs with its creator's access: if they've left or are no
        # longer an analyst, the schedule pauses instead of running as nobody.
        membership = (
            await self.session.execute(
                select(Membership).where(Membership.organization_id == org_id, Membership.user_id == user_id)
            )
        ).scalar_one_or_none()
        dataset = await DatasetRepository(self.session).get_by_id_for_org(schedule.dataset_id, org_id)
        problem = None
        if membership is None or not role_at_least(membership.role, OrgRole.ANALYST):
            problem = "Paused: the person who created this schedule is no longer an analyst in this organization"
        elif dataset is None:
            problem = "Paused: the dataset no longer exists"
        if problem:
            schedule.is_active = False
            schedule.last_status, schedule.last_error = "failed", problem
            schedule.last_run_at = datetime.now(UTC)
            await self.session.commit()
            return "paused"

        dataset_name, schedule_id, report_format = dataset.name, schedule.id, schedule.format
        try:
            df = await asyncio.to_thread(load_dataset_frame, dataset)
            columns = [{"name": c.name, "inferred_type": c.inferred_type} for c in dataset.columns]
            params = schedule.parameters or {}
            report = await ReportService(self.session).generate(
                org_id,
                user_id,
                dataset.id,
                dataset.name,
                df,
                columns,
                ReportFormat(schedule.format),
                params.get("metric_column"),
                params.get("groupby_column"),
                params.get("date_column"),
                bool(params.get("include_forecast")),
                extra_parameters={"schedule_id": str(schedule.id)},
            )
        except Exception as exc:  # noqa: BLE001 - recorded on the schedule and shown to its owner
            await self.session.rollback()
            schedule = await self.session.get(ReportSchedule, schedule_id)
            schedule.last_status, schedule.last_error = "failed", str(exc)[:500]
            schedule.last_run_at = datetime.now(UTC)
            notifications.notify_user(
                org_id, user_id, kind="report.schedule_failed",
                title=f"Scheduled report for {dataset_name} failed", body=str(exc)[:300], link=link,
            )
            await self.session.commit()
            return "failed"

        schedule.last_status, schedule.last_error = "ok", None
        schedule.last_run_at = datetime.now(UTC)
        schedule.last_report_id = report.id
        notifications.notify_user(
            org_id, user_id, kind="report.scheduled",
            title=f"Your scheduled report for {dataset_name} is ready",
            body=f"{report_format.upper()} · {when}", link=link,
        )
        await self.session.commit()
        return "ok"

    async def run_due(self, now: datetime | None = None) -> dict:
        """Runs every active schedule whose time has come. Safe with several workers:
        each schedule is claimed by moving its next run forward first."""
        now = now or datetime.now(UTC)
        summary = {"due": 0, "ok": 0, "failed": 0, "paused": 0}
        due = (
            await self.session.execute(
                select(ReportSchedule.id, ReportSchedule.next_run_at).where(
                    ReportSchedule.is_active.is_(True), ReportSchedule.next_run_at <= now
                )
            )
        ).all()
        for schedule_id, claimed_at in due:
            schedule = await self.session.get(ReportSchedule, schedule_id)
            # Missed runs (the server was down) collapse into one: next is after now.
            new_next = schedule_next_run(schedule, max(now, _aware(claimed_at)))
            claimed = await self.session.execute(
                update(ReportSchedule)
                .where(ReportSchedule.id == schedule_id, ReportSchedule.next_run_at == claimed_at)
                .values(next_run_at=new_next)
                .execution_options(synchronize_session=False)
            )
            await self.session.commit()
            if claimed.rowcount != 1:
                continue  # another worker took it
            summary["due"] += 1
            await self.session.refresh(schedule)
            try:
                summary[await self.run(schedule)] += 1
            except Exception:  # noqa: BLE001 - one schedule must not stop the others
                logger.exception("Scheduled report %s failed", schedule_id)
                await self.session.rollback()
                summary["failed"] += 1
        return summary
