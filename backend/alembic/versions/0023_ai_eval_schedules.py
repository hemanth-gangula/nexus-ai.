"""scheduled AI evaluation runs

Revision ID: 0023_ai_eval_schedules
Revises: 0022_report_schedules
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0023_ai_eval_schedules"
down_revision = "0022_report_schedules"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_eval_schedules",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("suite", sa.String(length=50), nullable=False),
        sa.Column("updated_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("frequency", sa.String(length=10), nullable=False),
        sa.Column("weekday", sa.Integer(), nullable=True),
        sa.Column("day_of_month", sa.Integer(), nullable=True),
        sa.Column("hour", sa.Integer(), nullable=False),
        sa.Column("minute", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("timezone", sa.String(length=64), nullable=False, server_default="UTC"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_status", sa.String(length=10), nullable=True),
        sa.Column("last_error", sa.Text(), nullable=True),
        sa.Column("last_run_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("organization_id", "suite", name="uq_ai_eval_schedule_org_suite"),
    )
    op.create_index("ix_ai_eval_schedules_organization_id", "ai_eval_schedules", ["organization_id"])
    op.create_index("ix_ai_eval_schedules_next_run_at", "ai_eval_schedules", ["next_run_at"])
    op.add_column("ai_eval_runs", sa.Column("schedule_id", postgresql.UUID(as_uuid=True), nullable=True))


def downgrade() -> None:
    op.drop_column("ai_eval_runs", "schedule_id")
    op.drop_index("ix_ai_eval_schedules_next_run_at", table_name="ai_eval_schedules")
    op.drop_index("ix_ai_eval_schedules_organization_id", table_name="ai_eval_schedules")
    op.drop_table("ai_eval_schedules")
