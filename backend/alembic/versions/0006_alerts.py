"""add alert_rules and alert_events tables (Module 11 - Alerts & Monitoring)

Revision ID: 0006_alerts
Revises: 0005_reports
Create Date: 2026-12-18

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0006_alerts"
down_revision: Union[str, None] = "0005_reports"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    metric_type_enum = postgresql.ENUM("threshold", "anomaly", name="alertmetrictype")
    aggregation_enum = postgresql.ENUM("sum", "mean", name="alertaggregation")
    condition_enum = postgresql.ENUM("gt", "gte", "lt", "lte", "eq", name="alertcondition")
    severity_enum = postgresql.ENUM("info", "warning", "critical", name="alertseverity")
    event_status_enum = postgresql.ENUM("triggered", "acknowledged", "resolved", name="alerteventstatus")

    op.create_table(
        "alert_rules",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id"),
            nullable=False,
        ),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("datasets.id"), nullable=False),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id")),
        sa.Column("name", sa.String(255), nullable=False),
        sa.Column("metric_type", metric_type_enum, nullable=False),
        sa.Column("severity", severity_enum, nullable=False, server_default="warning"),
        sa.Column("is_active", sa.Boolean, server_default=sa.true()),
        sa.Column("metric_column", sa.String(255), nullable=True),
        sa.Column("aggregation", aggregation_enum, nullable=True, server_default="sum"),
        sa.Column("condition", condition_enum, nullable=True),
        sa.Column("threshold_value", sa.Float, nullable=True),
        sa.Column("anomaly_columns", postgresql.JSONB, server_default="[]"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_alert_rules_organization_id", "alert_rules", ["organization_id"])

    op.create_table(
        "alert_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("alert_rule_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("alert_rules.id"), nullable=False),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id"),
            nullable=False,
        ),
        sa.Column("observed_value", sa.Float, nullable=True),
        sa.Column("message", sa.Text, nullable=False),
        sa.Column("severity", severity_enum, nullable=False),
        sa.Column("status", event_status_enum, nullable=False, server_default="triggered"),
        sa.Column("details", postgresql.JSONB, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_alert_events_alert_rule_id", "alert_events", ["alert_rule_id"])
    op.create_index("ix_alert_events_organization_id", "alert_events", ["organization_id"])


def downgrade() -> None:
    op.drop_table("alert_events")
    op.drop_table("alert_rules")
    postgresql.ENUM(name="alerteventstatus").drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name="alertseverity").drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name="alertcondition").drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name="alertaggregation").drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name="alertmetrictype").drop(op.get_bind(), checkfirst=True)
