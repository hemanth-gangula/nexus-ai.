"""dismiss workflow requests

Revision ID: 0019_dismiss_workflow_requests
Revises: 0018_slack_alerts
Create Date: 2026-12-25

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0019_dismiss_workflow_requests"
down_revision: Union[str, None] = "0018_slack_alerts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        # Allowed inside a transaction on Postgres 12+; the value isn't used in this migration.
        op.execute("ALTER TYPE workflowstatus ADD VALUE IF NOT EXISTS 'dismissed'")
    op.add_column(
        "workflow_executions",
        sa.Column("decided_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
    )
    op.add_column("workflow_executions", sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("workflow_executions", sa.Column("dismiss_reason", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("workflow_executions", "dismiss_reason")
    op.drop_column("workflow_executions", "decided_at")
    op.drop_column("workflow_executions", "decided_by_user_id")
    if op.get_bind().dialect.name == "postgresql":
        # Postgres can't drop an enum value: turn dismissed rows back into failed ones first.
        op.execute("UPDATE workflow_executions SET status = 'failed' WHERE status = 'dismissed'")
