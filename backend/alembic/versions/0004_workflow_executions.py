"""add workflow_executions table (Module 9 - n8n Automation)

Revision ID: 0004_automation
Revises: 0003_rag
Create Date: 2026-12-17

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0004_automation"
down_revision: Union[str, None] = "0003_rag"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    direction_enum = postgresql.ENUM("outbound", "inbound", name="workflowdirection")
    status_enum = postgresql.ENUM("pending_approval", "success", "failed", name="workflowstatus")

    op.create_table(
        "workflow_executions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id"),
            nullable=False,
        ),
        sa.Column("triggered_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("workflow_name", sa.String(255), nullable=False),
        sa.Column("direction", direction_enum, nullable=False),
        sa.Column("status", status_enum, nullable=False),
        sa.Column("payload", postgresql.JSONB, server_default="{}"),
        sa.Column("response", postgresql.JSONB, nullable=True),
        sa.Column("error_message", sa.Text, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_workflow_executions_organization_id", "workflow_executions", ["organization_id"])


def downgrade() -> None:
    op.drop_table("workflow_executions")
    postgresql.ENUM(name="workflowstatus").drop(op.get_bind(), checkfirst=True)
    postgresql.ENUM(name="workflowdirection").drop(op.get_bind(), checkfirst=True)
