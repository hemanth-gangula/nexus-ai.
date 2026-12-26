"""dataset sheet name

Revision ID: 0021_dataset_sheet_name
Revises: 0020_agent_conversations
"""

import sqlalchemy as sa

from alembic import op

revision = "0021_dataset_sheet_name"
down_revision = "0020_agent_conversations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Existing Excel datasets keep NULL, which means the first sheet - what they were imported from.
    op.add_column("datasets", sa.Column("sheet_name", sa.String(length=255), nullable=True))


def downgrade() -> None:
    op.drop_column("datasets", "sheet_name")
