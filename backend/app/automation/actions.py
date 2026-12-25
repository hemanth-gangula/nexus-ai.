"""Actions an inbound webhook (n8n, or a script with an API key) can run.

A fixed allow-list: an action name not listed here is rejected, never
looked up dynamically. Every action runs as the API key's user, inside the
key's organization, and only touches that organization's data.
"""

import asyncio
import uuid
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.alerts.evaluator import AlertEvaluationError
from app.alerts.scheduler import read_dataset_frame
from app.email.sender import EmailSender
from app.models.alert import AlertRule
from app.models.report import ReportFormat
from app.models.user import User
from app.repositories.dataset_repository import DatasetRepository
from app.services.alert_service import AlertService
from app.services.notification_service import NotificationService
from app.services.report_service import ReportService


class ActionError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


class NotifyPayload(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(default="", max_length=1000)
    # Only a page inside the app: a webhook can't make the bell link elsewhere.
    link: str | None = Field(default=None, max_length=300)
    min_role: Literal["viewer", "analyst", "admin", "owner"] = "viewer"

    @field_validator("link")
    @classmethod
    def _internal_link(cls, value: str | None) -> str | None:
        if value is None or value == "":
            return None
        if not value.startswith("/dashboard") or "//" in value or "\\" in value:
            raise ValueError("link must be a page inside the app, starting with /dashboard")
        return value


class CheckAlertsPayload(BaseModel):
    dataset_id: uuid.UUID | None = None


class GenerateReportPayload(BaseModel):
    dataset_id: uuid.UUID
    format: ReportFormat = ReportFormat.PDF
    metric_column: str | None = None
    groupby_column: str | None = None
    date_column: str | None = None
    include_forecast: bool = False
    notify: bool = True


ACTIONS = {
    "notify": "Send an in-app notification to members",
    "check_alerts": "Check the organization's active alert rules now",
    "generate_report": "Generate a report for a dataset",
}


def _parse(model: type[BaseModel], payload: dict) -> BaseModel:
    try:
        return model.model_validate(payload)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'payload'}: {e['msg']}" for e in exc.errors()
        )
        raise ActionError(422, f"Invalid payload: {problems}") from exc


async def run_action(
    session: AsyncSession,
    actor: User,
    organization_id: uuid.UUID,
    action: str,
    payload: dict,
    email_sender: EmailSender | None,
) -> dict:
    if action == "notify":
        return await _notify(session, organization_id, _parse(NotifyPayload, payload))
    if action == "check_alerts":
        return await _check_alerts(session, organization_id, _parse(CheckAlertsPayload, payload), email_sender)
    if action == "generate_report":
        return await _generate_report(session, actor, organization_id, _parse(GenerateReportPayload, payload))
    raise ActionError(400, f"Unknown action '{action}'. Available: {', '.join(ACTIONS)}.")


async def _notify(session: AsyncSession, organization_id: uuid.UUID, p: NotifyPayload) -> dict:
    from app.models.membership import OrgRole

    count = await NotificationService(session).notify_members(
        organization_id,
        kind="automation.notify",
        title=p.title,
        body=p.body,
        link=p.link or "/dashboard/automation",
        min_role=OrgRole(p.min_role),
    )
    await session.commit()
    return {"notified": count}


async def _check_alerts(
    session: AsyncSession, organization_id: uuid.UUID, p: CheckAlertsPayload, email_sender: EmailSender | None
) -> dict:
    stmt = select(AlertRule).where(AlertRule.organization_id == organization_id, AlertRule.is_active.is_(True))
    if p.dataset_id is not None:
        if await DatasetRepository(session).get_by_id_for_org(p.dataset_id, organization_id) is None:
            raise ActionError(404, "Dataset not found")
        stmt = stmt.where(AlertRule.dataset_id == p.dataset_id)
    rules = (await session.execute(stmt.order_by(AlertRule.created_at))).scalars().all()

    service = AlertService(session, email_sender=email_sender)
    frames = {}
    results = []
    for rule in rules:
        entry = {"rule_id": str(rule.id), "name": rule.name}
        try:
            if rule.dataset_id not in frames:
                dataset = await DatasetRepository(session).get_by_id_for_org(rule.dataset_id, organization_id)
                if dataset is None:
                    raise AlertEvaluationError("dataset no longer exists")
                frames[rule.dataset_id] = await asyncio.to_thread(read_dataset_frame, dataset)
            # Same as a scheduled check: an alert that is still open isn't repeated.
            triggered, message, _, event = await service.evaluate_rule(
                rule, frames[rule.dataset_id], skip_if_open=True
            )
            entry.update(triggered=triggered, new_alert=event is not None, message=message)
        except AlertEvaluationError as exc:
            # Raised before anything is written, so there is nothing to roll back.
            entry.update(triggered=False, new_alert=False, error=str(exc)[:300])
        results.append(entry)
    return {
        "checked": len(results),
        "triggered": sum(1 for r in results if r["triggered"]),
        "new_alerts": sum(1 for r in results if r["new_alert"]),
        "failed": sum(1 for r in results if "error" in r),
        "rules": results,
    }


async def _generate_report(
    session: AsyncSession, actor: User, organization_id: uuid.UUID, p: GenerateReportPayload
) -> dict:
    dataset = await DatasetRepository(session).get_by_id_for_org(p.dataset_id, organization_id)
    if dataset is None:
        raise ActionError(404, "Dataset not found")
    column_names = {c.name for c in dataset.columns}
    for field in ("metric_column", "groupby_column", "date_column"):
        value = getattr(p, field)
        if value is not None and value not in column_names:
            raise ActionError(422, f"Invalid payload: {field}: column '{value}' is not in {dataset.name}")

    df = await asyncio.to_thread(read_dataset_frame, dataset)
    columns = [{"name": c.name, "inferred_type": c.inferred_type} for c in dataset.columns]
    report = await ReportService(session).generate(
        organization_id,
        actor.id,
        dataset.id,
        dataset.name,
        df,
        columns,
        p.format,
        p.metric_column,
        p.groupby_column,
        p.date_column,
        p.include_forecast,
    )
    notified = 0
    if p.notify:
        notified = await NotificationService(session).notify_members(
            organization_id,
            kind="report.ready",
            title=f"Report ready: {dataset.name}",
            body=f"A {p.format.value.upper()} report was generated by automation.",
            link="/dashboard/reports",
        )
        await session.commit()
    return {"report_id": str(report.id), "format": p.format.value, "dataset": dataset.name, "notified": notified}
