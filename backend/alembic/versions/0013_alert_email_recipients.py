"""alert email recipients

Revision ID: 0013_alert_email_recipients
Revises: 0012_api_keys
Create Date: 2026-12-25

"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "0013_alert_email_recipients"
down_revision: Union[str, None] = "0012_api_keys"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "alert_rules",
        sa.Column("email_recipient_ids", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )


def downgrade() -> None:
    op.drop_column("alert_rules", "email_recipient_ids")
