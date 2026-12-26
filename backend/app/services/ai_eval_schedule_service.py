"""Scheduled AI evaluation runs: one optional schedule per suite per
organization. A scheduled run that scores worse than the run before it, or
fails, notifies the organization's admins."""

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.groq_client import ChatClient, get_chat_client
from app.models.ai_eval_schedule import AIEvalSchedule
from app.models.ai_observability import AIEvalRun
from app.models.membership import OrgRole
from app.reporting.schedule_time import describe, next_run_after
from app.services.ai_eval_service import SUITES, run_and_store
from app.services.notification_service import NotificationService

logger = logging.getLogger("nexus.ai_eval_schedules")
LINK = "/dashboard/ai-observability"


def _aware(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


def next_run(schedule: AIEvalSchedule, after: datetime) -> datetime:
    return next_run_after(
        after,
        frequency=schedule.frequency,
        hour=schedule.hour,
        minute=schedule.minute,
        weekday=schedule.weekday,
        day_of_month=schedule.day_of_month,
        timezone=schedule.timezone,
    )


def description(schedule: AIEvalSchedule) -> str:
    return describe(
        schedule.frequency, schedule.hour, schedule.minute, schedule.weekday, schedule.day_of_month, schedule.timezone
    )


class EvalScheduleService:
    def __init__(self, session: AsyncSession, client_factory: Callable[[], ChatClient | None] = get_chat_client):
        self.session = session
        self.client_factory = client_factory

    async def list_for_org(self, organization_id: uuid.UUID) -> list[AIEvalSchedule]:
        rows = await self.session.execute(
            select(AIEvalSchedule).where(AIEvalSchedule.organization_id == organization_id).order_by(AIEvalSchedule.suite)
        )
        return list(rows.scalars().all())

    async def get(self, organization_id: uuid.UUID, suite: str) -> AIEvalSchedule | None:
        return (
            await self.session.execute(
                select(AIEvalSchedule).where(AIEvalSchedule.organization_id == organization_id, AIEvalSchedule.suite == suite)
            )
        ).scalar_one_or_none()

    async def save(self, organization_id: uuid.UUID, suite: str, user_id: uuid.UUID, **fields) -> AIEvalSchedule:
        """Creates or replaces the suite's schedule; the next run is worked out from now."""
        schedule = await self.get(organization_id, suite)
        if schedule is None:
            schedule = AIEvalSchedule(organization_id=organization_id, suite=suite)
            self.session.add(schedule)
        for name, value in fields.items():
            setattr(schedule, name, value)
        schedule.updated_by_user_id = user_id
        schedule.next_run_at = next_run(schedule, datetime.now(UTC))
        await self.session.flush()
        return schedule

    async def _previous_run(self, run: AIEvalRun) -> AIEvalRun | None:
        return (
            await self.session.execute(
                select(AIEvalRun)
                .where(
                    AIEvalRun.organization_id == run.organization_id,
                    AIEvalRun.suite == run.suite,
                    AIEvalRun.status == "completed",
                    AIEvalRun.id != run.id,
                    AIEvalRun.created_at < run.created_at,
                )
                .order_by(AIEvalRun.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    async def run(self, schedule: AIEvalSchedule) -> str:
        """Runs the suite now. Returns "ok", "worse" or "failed"; commits."""
        org_id, suite, schedule_id = schedule.organization_id, schedule.suite, schedule.id
        label = SUITES.get(suite, suite)
        notes = NotificationService(self.session)
        client = self.client_factory()
        run = None
        error = None
        if client is None:
            error = "AI is not configured on this deployment (no GROQ_API_KEY)"
        else:
            try:
                run = await run_and_store(self.session, org_id, suite, client, schedule_id=schedule_id)
                if run.status == "failed":
                    error = run.error_message or "Every question failed"
            except Exception as exc:  # noqa: BLE001 - recorded on the schedule and sent to admins
                logger.exception("Scheduled evaluation %s failed", schedule_id)
                await self.session.rollback()
                run, error = None, str(exc)[:500]

        schedule = await self.session.get(AIEvalSchedule, schedule_id)
        schedule.last_run_at = datetime.now(UTC)
        schedule.last_run_id = run.id if run is not None else None
        if error:
            schedule.last_status, schedule.last_error = "failed", error
            await notes.notify_members(
                org_id, kind="ai_eval.failed", min_role=OrgRole.ADMIN, link=LINK,
                title=f"Scheduled evaluation failed: {label}", body=error[:300],
            )
            await self.session.commit()
            return "failed"

        previous = await self._previous_run(run)
        score = f"{run.passed_count}/{run.case_count}"
        worse = previous is not None and previous.case_count and (
            run.passed_count / max(run.case_count, 1) < previous.passed_count / previous.case_count
        )
        schedule.last_error = None
        if worse:
            schedule.last_status = "worse"
            await notes.notify_members(
                org_id, kind="ai_eval.worse", min_role=OrgRole.ADMIN, link=LINK,
                title=f"AI answers got worse: {label} passed {score} (was {previous.passed_count}/{previous.case_count})",
                body="Open AI observability to see which questions failed.",
            )
        else:
            schedule.last_status = "ok"
        await self.session.commit()
        return "worse" if worse else "ok"

    async def run_due(self, now: datetime | None = None) -> dict:
        """Runs every active schedule whose time has come; each is claimed first
        (its next run moved forward), so several workers don't repeat it."""
        now = now or datetime.now(UTC)
        summary = {"due": 0, "ok": 0, "worse": 0, "failed": 0}
        due = (
            await self.session.execute(
                select(AIEvalSchedule.id, AIEvalSchedule.next_run_at).where(
                    AIEvalSchedule.is_active.is_(True), AIEvalSchedule.next_run_at <= now
                )
            )
        ).all()
        for schedule_id, claimed_at in due:
            schedule = await self.session.get(AIEvalSchedule, schedule_id)
            new_next = next_run(schedule, max(now, _aware(claimed_at)))
            claimed = await self.session.execute(
                update(AIEvalSchedule)
                .where(AIEvalSchedule.id == schedule_id, AIEvalSchedule.next_run_at == claimed_at)
                .values(next_run_at=new_next)
                .execution_options(synchronize_session=False)
            )
            await self.session.commit()
            if claimed.rowcount != 1:
                continue
            summary["due"] += 1
            await self.session.refresh(schedule)
            try:
                summary[await self.run(schedule)] += 1
            except Exception:  # noqa: BLE001 - one schedule must not stop the others
                logger.exception("Scheduled evaluation %s failed", schedule_id)
                await self.session.rollback()
                summary["failed"] += 1
        return summary
