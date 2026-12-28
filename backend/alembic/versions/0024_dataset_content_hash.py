"""dataset content hash

Revision ID: 0024_dataset_content_hash
Revises: 0023_ai_eval_schedules
"""

import sqlalchemy as sa

from alembic import op

revision = "0024_dataset_content_hash"
down_revision = "0023_ai_eval_schedules"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # SHA-256 of the uploaded file, to warn before the same file is uploaded
    # again. Existing datasets keep NULL; the duplicate check fills it in from
    # the stored file the first time a file of the same size is checked.
    op.add_column("datasets", sa.Column("content_sha256", sa.String(length=64), nullable=True))
    op.create_index("ix_datasets_org_content_sha256", "datasets", ["organization_id", "content_sha256"])


def downgrade() -> None:
    op.drop_index("ix_datasets_org_content_sha256", table_name="datasets")
    op.drop_column("datasets", "content_sha256")
