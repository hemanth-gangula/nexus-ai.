import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy import true as sa_true
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class ReportSchedule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A report generated again and again on a schedule (daily, weekly or monthly).

    Times are wall-clock times in `timezone` (e.g. "Monday 09:00 Asia/Kolkata");
    `next_run_at` is the next one, in UTC, which the runner looks for."""

    __tablename__ = "report_schedules"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("datasets.id"), nullable=False)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    format: Mapped[str] = mapped_column(String(10), nullable=False)  # a ReportFormat value
    parameters: Mapped[dict] = mapped_column(JSON, default=dict)  # metric/groupby/date columns, include_forecast
    frequency: Mapped[str] = mapped_column(String(10), nullable=False)  # daily | weekly | monthly
    weekday: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 0 = Monday (weekly)
    day_of_month: Mapped[int | None] = mapped_column(Integer, nullable=True)  # 1-28 (monthly)
    hour: Mapped[int] = mapped_column(Integer, nullable=False)
    minute: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="UTC")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default=sa_true())
    next_run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_status: Mapped[str | None] = mapped_column(String(10), nullable=True)  # ok | failed
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_report_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
