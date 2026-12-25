import enum
import uuid
from datetime import datetime

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin, enum_values


class WorkflowDirection(str, enum.Enum):
    OUTBOUND = "outbound"  # NEXUS AI -> n8n
    INBOUND = "inbound"  # n8n (or any webhook caller) -> NEXUS AI


class WorkflowStatus(str, enum.Enum):
    PENDING_APPROVAL = "pending_approval"
    SUCCESS = "success"
    FAILED = "failed"
    DISMISSED = "dismissed"  # a pending request turned down by an admin or withdrawn by its requester


class WorkflowExecution(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Execution history for every automation trigger, in either direction -
    the audit trail the spec requires ('Provide execution history and
    failure information')."""

    __tablename__ = "workflow_executions"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    triggered_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    workflow_name: Mapped[str] = mapped_column(String(255), nullable=False)
    direction: Mapped[WorkflowDirection] = mapped_column(
        SAEnum(WorkflowDirection, values_callable=enum_values), nullable=False
    )
    status: Mapped[WorkflowStatus] = mapped_column(
        SAEnum(WorkflowStatus, values_callable=enum_values), nullable=False
    )
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    response: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    error_message: Mapped[str] = mapped_column(Text, default="")
    # Who approved or dismissed a pending request, and when (migration 0019).
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    dismiss_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
