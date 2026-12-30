"""Audit trail for security-relevant and data-changing actions.

Entries are written with `record()` (added to the caller's session, so it
commits atomically with the action when the caller commits) or
`record_and_commit()` (for endpoints whose service layer has already
committed the action itself). An audit write never runs before the action
succeeds, so the log never claims something happened that didn't."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.user import User


class AuditAction:
    LOGIN_SUCCEEDED = "auth.login_succeeded"
    LOGIN_FAILED = "auth.login_failed"
    PASSWORD_CHANGED = "auth.password_changed"
    PASSWORD_RESET_REQUESTED = "auth.password_reset_requested"
    PASSWORD_RESET = "auth.password_reset"
    ORG_CREATED = "organization.created"
    ORG_UPDATED = "organization.updated"
    AI_RETENTION_CHANGED = "organization.ai_retention_changed"
    AI_DATA_PURGED = "ai.data_purged"
    SLACK_CONNECTED = "integration.slack_connected"
    SLACK_DISCONNECTED = "integration.slack_disconnected"
    MEMBER_JOINED = "member.joined"
    MEMBER_ROLE_CHANGED = "member.role_changed"
    MEMBER_REMOVED = "member.removed"
    MEMBER_LEFT = "member.left"
    INVITATION_CREATED = "invitation.created"
    INVITATION_REVOKED = "invitation.revoked"
    DATASET_UPLOADED = "dataset.uploaded"
    DATASET_IMPORTED = "dataset.imported"
    DATASET_DELETED = "dataset.deleted"
    TRANSFORMATION_APPLIED = "dataset.transformation_applied"
    REPORT_GENERATED = "report.generated"
    REPORT_SCHEDULE_CREATED = "report_schedule.created"
    REPORT_SCHEDULE_UPDATED = "report_schedule.updated"
    REPORT_SCHEDULE_DELETED = "report_schedule.deleted"
    REPORT_SCHEDULE_RUN = "report_schedule.run_now"
    AI_EVAL_SCHEDULE_SAVED = "ai_eval_schedule.saved"
    AI_EVAL_SCHEDULE_DELETED = "ai_eval_schedule.deleted"
    ALERT_RULE_CREATED = "alert_rule.created"
    ALERT_RULE_UPDATED = "alert_rule.updated"
    ALERT_RULE_DELETED = "alert_rule.deleted"
    DOCUMENT_UPLOADED = "document.uploaded"
    DOCUMENT_DELETED = "document.deleted"
    WORKFLOW_TRIGGER_REQUESTED = "workflow.trigger_requested"
    WORKFLOW_TRIGGERED = "workflow.triggered"
    WORKFLOW_REQUEST_DISMISSED = "workflow.request_dismissed"
    AUTOMATION_ACTION_RUN = "automation.action_run"
    AI_EVALUATION_RUN = "ai.evaluation_run"
    API_KEY_CREATED = "api_key.created"
    API_KEY_REVOKED = "api_key.revoked"
    ML_MODEL_SAVED = "ml_model.saved"
    ML_MODEL_DELETED = "ml_model.deleted"
    ANALYSIS_SAVED = "analysis.saved"
    ANALYSIS_RENAMED = "analysis.renamed"
    ANALYSIS_DELETED = "analysis.deleted"
    DASHBOARD_CREATED = "dashboard.created"
    DASHBOARD_UPDATED = "dashboard.updated"
    DASHBOARD_DELETED = "dashboard.deleted"
    RAG_EVALUATION_RUN = "rag.evaluation_run"


@dataclass(frozen=True)
class RequestMeta:
    ip_address: str | None = None
    user_agent: str | None = None


def get_request_meta(request: Request) -> RequestMeta:
    """FastAPI dependency: who/where a request came from, for the audit row."""
    return RequestMeta(
        ip_address=request.client.host if request.client else None,
        user_agent=(request.headers.get("user-agent") or "")[:512] or None,
    )


def _with_api_key(details: dict, actor: User | None) -> dict:
    """Actions taken with an API key are attributed to the key's creator;
    the key itself is named in the details so the log shows which one."""
    scope = getattr(actor, "api_key_scope", None)
    if scope is None:
        return details
    return {**details, "via_api_key": scope.prefix}


class AuditService:
    def __init__(self, session: AsyncSession):
        self.session = session

    def record(
        self,
        organization_id: uuid.UUID,
        action: str,
        actor: User | None,
        resource_type: str | None = None,
        resource_id: uuid.UUID | str | None = None,
        details: dict | None = None,
        meta: RequestMeta | None = None,
    ) -> AuditLog:
        entry = AuditLog(
            # Set in Python (microsecond precision) rather than relying on the
            # server default, which is the *transaction* start time in Postgres
            # and second-resolution in SQLite - both would tie on ordering.
            created_at=datetime.now(UTC),
            organization_id=organization_id,
            actor_user_id=actor.id if actor else None,
            actor_email=actor.email if actor else None,
            action=action,
            resource_type=resource_type,
            resource_id=str(resource_id) if resource_id is not None else None,
            details=_with_api_key(details or {}, actor),
            ip_address=meta.ip_address if meta else None,
            user_agent=meta.user_agent if meta else None,
        )
        self.session.add(entry)
        return entry

    async def record_and_commit(self, *args, **kwargs) -> AuditLog:
        entry = self.record(*args, **kwargs)
        await self.session.commit()
        return entry
