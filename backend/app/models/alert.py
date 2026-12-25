import enum
import uuid

from sqlalchemy import JSON, Float, ForeignKey, String, Text
from sqlalchemy import Enum as SAEnum
from sqlalchemy import Boolean
from sqlalchemy import false as sa_false
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin, enum_values


class AlertMetricType(str, enum.Enum):
    THRESHOLD = "threshold"
    ANOMALY = "anomaly"


class AlertAggregation(str, enum.Enum):
    SUM = "sum"
    MEAN = "mean"


class AlertCondition(str, enum.Enum):
    GT = "gt"
    GTE = "gte"
    LT = "lt"
    LTE = "lte"
    EQ = "eq"


class AlertSeverity(str, enum.Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class AlertEventStatus(str, enum.Enum):
    TRIGGERED = "triggered"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"


class AlertRule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A monitoring rule evaluated on demand (or by an n8n-scheduled call
    into /alerts/rules/{id}/evaluate) against one dataset's current data -
    never against a cached/stale snapshot. Two independent rule shapes:
    threshold (reuses app.analytics.kpi's aggregation) and anomaly (reuses
    app.ml.anomaly_detection's Local Outlier Factor) - no new statistical
    method was invented for this module."""

    __tablename__ = "alert_rules"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("datasets.id"), nullable=False)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    metric_type: Mapped[AlertMetricType] = mapped_column(
        SAEnum(AlertMetricType, values_callable=enum_values), nullable=False
    )
    severity: Mapped[AlertSeverity] = mapped_column(
        SAEnum(AlertSeverity, values_callable=enum_values), nullable=False, default=AlertSeverity.WARNING
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Threshold-type fields - null for anomaly-type rules.
    metric_column: Mapped[str | None] = mapped_column(String(255), nullable=True)
    aggregation: Mapped[AlertAggregation | None] = mapped_column(
        SAEnum(AlertAggregation, values_callable=enum_values), nullable=True, default=AlertAggregation.SUM
    )
    condition: Mapped[AlertCondition | None] = mapped_column(
        SAEnum(AlertCondition, values_callable=enum_values), nullable=True
    )
    threshold_value: Mapped[float | None] = mapped_column(Float, nullable=True)

    # Anomaly-type field - empty for threshold-type rules.
    anomaly_columns: Mapped[list] = mapped_column(JSON, default=list)

    # Members (user ids, as strings) emailed when the rule triggers.
    email_recipient_ids: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    # Post to the organization's Slack channel when the rule triggers.
    notify_slack: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false(), nullable=False)


class AlertEvent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One triggered instance of an AlertRule - `created_at` (from
    TimestampMixin) is the trigger timestamp. Never created for a rule
    that didn't actually breach its condition - evaluating a rule that
    stays within bounds returns a response but writes nothing here."""

    __tablename__ = "alert_events"

    alert_rule_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("alert_rules.id"), nullable=False, index=True
    )
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    observed_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[AlertSeverity] = mapped_column(SAEnum(AlertSeverity, values_callable=enum_values), nullable=False)
    status: Mapped[AlertEventStatus] = mapped_column(
        SAEnum(AlertEventStatus, values_callable=enum_values), nullable=False, default=AlertEventStatus.TRIGGERED
    )
    details: Mapped[dict] = mapped_column(JSON, default=dict)
