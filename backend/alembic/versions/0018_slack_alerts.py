"""slack alerts

Revision ID: 0018_slack_alerts
Revises: 0017_pgvector_embeddings
Create Date: 2026-12-25

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0018_slack_alerts"
down_revision: Union[str, None] = "0017_pgvector_embeddings"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column("slack_webhook_encrypted", sa.Text(), nullable=True))
    op.add_column("organizations", sa.Column("slack_channel_label", sa.String(length=100), nullable=True))
    op.add_column("organizations", sa.Column("slack_connected_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column(
        "alert_rules", sa.Column("notify_slack", sa.Boolean(), server_default=sa.false(), nullable=False)
    )


def downgrade() -> None:
    op.drop_column("alert_rules", "notify_slack")
    op.drop_column("organizations", "slack_connected_at")
    op.drop_column("organizations", "slack_channel_label")
    op.drop_column("organizations", "slack_webhook_encrypted")
