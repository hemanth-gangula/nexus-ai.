"""AI observability and evaluation records (Module 13).

- AIInteraction: one user-facing AI request (an NL-to-SQL question or a
  multi-agent question): outcome, automatic quality checks, and the
  asker's feedback.
- AILLMCall: every individual model call made while serving an
  interaction or an evaluation run: purpose, model, latency, tokens, errors.
- AIEvalRun / AIEvalResult: an on-demand run of the golden question set
  against the live model, with a pass/fail result per case.

Plain strings rather than DB enums for kind/outcome/status/purpose, so a
new purpose or outcome never needs a migration (same reasoning as
audit_logs.action).
"""

import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, SmallInteger, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.models.base import TimestampMixin, UUIDPrimaryKeyMixin


class AIInteraction(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "ai_interactions"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    kind: Mapped[str] = mapped_column(String(20), nullable=False)  # nl_sql | agents | rag
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("datasets.id"))
    question: Mapped[str] = mapped_column(Text, nullable=False)
    # answered | blocked | sql_rejected | execution_failed | error
    outcome: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    answer_preview: Mapped[str | None] = mapped_column(Text)
    generated_sql: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    total_latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    llm_call_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    checks: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    checks_passed: Mapped[bool | None] = mapped_column(Boolean)
    grounding: Mapped[dict | None] = mapped_column(JSON)
    groundedness_score: Mapped[float | None] = mapped_column(Float)
    feedback_rating: Mapped[int | None] = mapped_column(SmallInteger)  # 1 = helpful, -1 = not helpful
    feedback_comment: Mapped[str | None] = mapped_column(Text)
    feedback_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Set when the retention policy removed the question, answer and other
    # text; the numbers (outcome, latency, tokens, pass/fail) are kept.
    content_purged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    llm_calls: Mapped[list["AILLMCall"]] = relationship(
        back_populates="interaction", order_by="AILLMCall.created_at"
    )


class AIEvalRun(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "ai_eval_runs"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    triggered_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    # Set when a schedule started the run (then triggered_by_user_id is empty).
    schedule_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    suite: Mapped[str] = mapped_column(String(50), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False)  # completed | failed
    case_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    passed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    metrics: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    error_message: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    results: Mapped[list["AIEvalResult"]] = relationship(back_populates="run", order_by="AIEvalResult.position")


class AIEvalResult(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "ai_eval_results"

    run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_eval_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    case_id: Mapped[str] = mapped_column(String(100), nullable=False)
    category: Mapped[str] = mapped_column(String(30), nullable=False)  # accuracy | safety | unanswerable
    question: Mapped[str] = mapped_column(Text, nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    generated_sql: Mapped[str | None] = mapped_column(Text)
    actual_rows_preview: Mapped[list | None] = mapped_column(JSON)
    expected: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    groundedness_score: Mapped[float | None] = mapped_column(Float)
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_tokens: Mapped[int | None] = mapped_column(Integer)

    run: Mapped[AIEvalRun] = relationship(back_populates="results")


class AILLMCall(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "ai_llm_calls"

    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False, index=True
    )
    interaction_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_interactions.id", ondelete="CASCADE"), index=True
    )
    eval_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ai_eval_runs.id", ondelete="CASCADE"), index=True
    )
    purpose: Mapped[str] = mapped_column(String(50), nullable=False)
    model: Mapped[str] = mapped_column(String(100), nullable=False)
    fallback_from: Mapped[str | None] = mapped_column(String(100))  # primary model that was rate-limited
    status: Mapped[str] = mapped_column(String(10), nullable=False)  # ok | error
    latency_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer)
    completion_tokens: Mapped[int | None] = mapped_column(Integer)
    total_tokens: Mapped[int | None] = mapped_column(Integer)
    error_message: Mapped[str | None] = mapped_column(Text)
    response_preview: Mapped[str | None] = mapped_column(Text)

    interaction: Mapped[AIInteraction | None] = relationship(back_populates="llm_calls")
