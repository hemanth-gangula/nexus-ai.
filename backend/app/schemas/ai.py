import uuid
from typing import Any

from pydantic import BaseModel


class AskRequest(BaseModel):
    question: str


class AskResponseOut(BaseModel):
    blocked: bool
    blocked_reason: str | None = None
    question: str
    generated_sql: str | None = None
    validated_sql: str | None = None
    sql_rejected: bool | None = None
    rejection_reason: str | None = None
    execution_failed: bool | None = None
    execution_error: str | None = None
    columns: list[str] | None = None
    rows: list[dict[str, Any]] | None = None
    row_count: int | None = None
    explanation: str | None = None
    # Module 13: the recorded interaction (for feedback) and the automatic
    # quality checks run on this answer.
    interaction_id: uuid.UUID | None = None
    checks: list[dict[str, Any]] = []
    grounding: dict[str, Any] | None = None
