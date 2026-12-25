import uuid

from sqlalchemy import JSON, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class RagEvalCase(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """A labelled test question: passages containing `expected_text` (in
    `document_id`, when given) are the ones search should find."""

    __tablename__ = "rag_eval_cases"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    expected_text: Mapped[str] = mapped_column(String(500), nullable=False)
    # Not a foreign key: a deleted document leaves the case without matches,
    # which the evaluation reports instead of silently dropping the case.
    document_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)


class RagEvalRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "rag_eval_runs"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"), nullable=False)
    k: Mapped[int] = mapped_column(Integer, nullable=False)
    cases_scored: Mapped[int] = mapped_column(Integer, nullable=False)
    cases_skipped: Mapped[int] = mapped_column(Integer, nullable=False)
    passages: Mapped[int] = mapped_column(Integer, nullable=False)
    summary: Mapped[dict] = mapped_column(JSON, nullable=False)
    cases: Mapped[list] = mapped_column(JSON, nullable=False)
