"""AI Agents chats: one conversation per thread, private to the person who started it."""

import uuid

from sqlalchemy import JSON, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class AgentConversation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "agent_conversations"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="New chat")

    turns: Mapped[list["AgentTurn"]] = relationship(
        back_populates="conversation", order_by="AgentTurn.position", cascade="all, delete-orphan"
    )


class AgentTurn(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """One question and the team's full response to it."""

    __tablename__ = "agent_turns"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    # Each turn can be about a different dataset (or none); the name is kept as it was then.
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("datasets.id"))
    dataset_name: Mapped[str | None] = mapped_column(String(255))
    # The AgentAskResponseOut the person saw: plan, trace, specialist results, answer, checks.
    response: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    interaction_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))

    conversation: Mapped[AgentConversation] = relationship(back_populates="turns")
