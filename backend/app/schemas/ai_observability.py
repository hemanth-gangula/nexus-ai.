import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class LLMCallOut(BaseModel):
    id: uuid.UUID
    purpose: str
    model: str
    fallback_from: str | None
    status: str
    latency_ms: int
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    error_message: str | None
    response_preview: str | None
    created_at: datetime

    model_config = {"from_attributes": True, "protected_namespaces": ()}


class InteractionOut(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID | None
    kind: str
    dataset_id: uuid.UUID | None
    question: str
    outcome: str
    answer_preview: str | None
    generated_sql: str | None
    error_message: str | None
    total_latency_ms: int
    llm_call_count: int
    total_tokens: int | None
    checks: list[dict[str, Any]]
    checks_passed: bool | None
    groundedness_score: float | None
    feedback_rating: int | None
    # Set when the retention policy removed this question's text.
    content_purged_at: datetime | None = None
    feedback_comment: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class InteractionDetailOut(InteractionOut):
    prompt_tokens: int | None
    completion_tokens: int | None
    grounding: dict[str, Any] | None
    llm_calls: list[LLMCallOut]


class InteractionPageOut(BaseModel):
    items: list[InteractionOut]
    total: int
    limit: int
    offset: int


class FeedbackRequest(BaseModel):
    rating: Literal[1, -1]
    comment: str | None = Field(default=None, max_length=2000)


class EvalResultOut(BaseModel):
    position: int
    case_id: str
    category: str
    question: str
    passed: bool
    reason: str
    generated_sql: str | None
    actual_rows_preview: list[dict[str, Any]] | None
    expected: dict[str, Any]
    groundedness_score: float | None
    latency_ms: int
    total_tokens: int | None

    model_config = {"from_attributes": True}


class EvalRunOut(BaseModel):
    id: uuid.UUID
    suite: str
    model: str
    status: str
    case_count: int
    passed_count: int
    metrics: dict[str, Any]
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None
    schedule_id: uuid.UUID | None = None

    model_config = {"from_attributes": True, "protected_namespaces": ()}


class EvalRunDetailOut(EvalRunOut):
    results: list[EvalResultOut]


class EvalScheduleIn(BaseModel):
    frequency: Literal["daily", "weekly", "monthly"]
    hour: int = Field(ge=0, le=23)
    minute: int = Field(default=0, ge=0, le=59)
    weekday: int | None = Field(default=None, ge=0, le=6)
    day_of_month: int | None = Field(default=None, ge=1, le=28)
    timezone: str = Field(default="UTC", max_length=64)
    is_active: bool = True


class EvalScheduleOut(BaseModel):
    id: uuid.UUID
    suite: str
    frequency: str
    weekday: int | None
    day_of_month: int | None
    hour: int
    minute: int
    timezone: str
    description: str
    is_active: bool
    next_run_at: datetime
    last_run_at: datetime | None
    last_status: str | None
    last_error: str | None
    last_run_id: uuid.UUID | None
