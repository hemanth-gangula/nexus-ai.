"""stored files

Revision ID: 0027_stored_files
Revises: 0026_dashboards
"""

import sqlalchemy as sa

from alembic import op

revision = "0027_stored_files"
down_revision = "0026_dashboards"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "stored_files",
        sa.Column("path", sa.String(length=1024), primary_key=True),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("stored_files")
