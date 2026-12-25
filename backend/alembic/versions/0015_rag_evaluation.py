"""rag retrieval evaluation

Revision ID: 0015_rag_evaluation
Revises: 0014_ml_models
Create Date: 2026-12-25

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0015_rag_evaluation"
down_revision: Union[str, None] = "0014_ml_models"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _common() -> list:
    return [
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
    ]


def _timestamps() -> list:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    ]


def upgrade() -> None:
    op.create_table(
        "rag_eval_cases",
        *_common(),
        sa.Column("question", sa.Text(), nullable=False),
        sa.Column("expected_text", sa.String(500), nullable=False),
        sa.Column("document_id", postgresql.UUID(as_uuid=True), nullable=True),
        *_timestamps(),
    )
    op.create_index("ix_rag_eval_cases_organization_id", "rag_eval_cases", ["organization_id"])
    op.create_table(
        "rag_eval_runs",
        *_common(),
        sa.Column("k", sa.Integer(), nullable=False),
        sa.Column("cases_scored", sa.Integer(), nullable=False),
        sa.Column("cases_skipped", sa.Integer(), nullable=False),
        sa.Column("passages", sa.Integer(), nullable=False),
        sa.Column("summary", sa.JSON(), nullable=False),
        sa.Column("cases", sa.JSON(), nullable=False),
        *_timestamps(),
    )
    op.create_index("ix_rag_eval_runs_organization_id", "rag_eval_runs", ["organization_id"])


def downgrade() -> None:
    op.drop_index("ix_rag_eval_runs_organization_id", table_name="rag_eval_runs")
    op.drop_table("rag_eval_runs")
    op.drop_index("ix_rag_eval_cases_organization_id", table_name="rag_eval_cases")
    op.drop_table("rag_eval_cases")
