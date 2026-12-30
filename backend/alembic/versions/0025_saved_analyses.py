"""saved analyses

Revision ID: 0025_saved_analyses
Revises: 0024_dataset_content_hash
"""

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision = "0025_saved_analyses"
down_revision = "0024_dataset_content_hash"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "saved_analyses",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "dataset_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("datasets.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("created_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("note", sa.String(500), nullable=False, server_default=""),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("settings", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_saved_analyses_organization_id", "saved_analyses", ["organization_id"])
    op.create_index("ix_saved_analyses_dataset_id", "saved_analyses", ["dataset_id"])


def downgrade() -> None:
    op.drop_index("ix_saved_analyses_dataset_id", table_name="saved_analyses")
    op.drop_index("ix_saved_analyses_organization_id", table_name="saved_analyses")
    op.drop_table("saved_analyses")
