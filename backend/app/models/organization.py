import uuid
from datetime import datetime

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class Organization(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "organizations"

    name: Mapped[str] = mapped_column(String(255), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    # How long AI questions, answers and chats are kept (days); None keeps
    # them. Older content is removed by app/retention/purge.py.
    ai_retention_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ai_retention_last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Slack incoming webhook for alert messages, encrypted (app/security/secret_box.py).
    slack_webhook_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    slack_channel_label: Mapped[str | None] = mapped_column(String(100), nullable=True)
    slack_connected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    memberships: Mapped[list["Membership"]] = relationship(back_populates="organization")
