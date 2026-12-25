"""ai data retention

Revision ID: 0016_ai_retention
Revises: 0015_rag_evaluation
Create Date: 2026-12-25

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0016_ai_retention"
down_revision: Union[str, None] = "0015_rag_evaluation"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("ai_retention_days", sa.Integer(), nullable=True))
    op.add_column("organizations", sa.Column("ai_retention_last_run_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("ai_interactions", sa.Column("content_purged_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("ai_interactions", "content_purged_at")
    op.drop_column("organizations", "ai_retention_last_run_at")
    op.drop_column("organizations", "ai_retention_days")
