"""add datasets.parent_dataset_id and transformation_history table (Module 2 - ETL)

Revision ID: 0002_etl
Revises: 0001_initial
Create Date: 2026-12-17

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0002_etl"
down_revision: Union[str, None] = "0001_initial"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "datasets",
        sa.Column("parent_dataset_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("datasets.id"), nullable=True),
    )
    op.create_index("ix_datasets_parent_dataset_id", "datasets", ["parent_dataset_id"])

    op.create_table(
        "transformation_history",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "organization_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("organizations.id"),
            nullable=False,
        ),
        sa.Column("source_dataset_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("datasets.id"), nullable=False),
        sa.Column("result_dataset_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("datasets.id"), nullable=False),
        sa.Column("applied_by_user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id")),
        sa.Column("steps", postgresql.JSONB, server_default="[]"),
        sa.Column("step_summaries", postgresql.JSONB, server_default="[]"),
        sa.Column("row_count_before", sa.Integer, server_default="0"),
        sa.Column("row_count_after", sa.Integer, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index(
        "ix_transformation_history_organization_id", "transformation_history", ["organization_id"]
    )
    op.create_index(
        "ix_transformation_history_source_dataset_id", "transformation_history", ["source_dataset_id"]
    )


def downgrade() -> None:
    op.drop_table("transformation_history")
    op.drop_index("ix_datasets_parent_dataset_id", table_name="datasets")
    op.drop_column("datasets", "parent_dataset_id")
