import uuid
from typing import Any

from pydantic import BaseModel, Field


class AgentTurn(BaseModel):
    """An earlier question and answer in the same chat, for follow-ups."""

    question: str = Field(max_length=2000)
    answer: str = Field("", max_length=8000)


class AgentAskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    dataset_id: str | None = None
    # Earlier turns of the chat, oldest first. Not stored: the page keeps the chat.
    history: list[AgentTurn] = Field(default_factory=list, max_length=20)


class ExecutionLogEntryOut(BaseModel):
    agent: str
    status: str
    duration_ms: float
    detail: str


class AgentAskResponseOut(BaseModel):
    blocked: bool
    blocked_reason: str | None = None
    plan: list[str]
    execution_log: list[ExecutionLogEntryOut]
    data_engineer_result: dict[str, Any] | None = None
    sql_analyst_result: dict[str, Any] | None = None
    business_analyst_result: dict[str, Any] | None = None
    forecasting_result: dict[str, Any] | None = None
    rag_research_result: dict[str, Any] | None = None
    automation_result: dict[str, Any] | None = None
    final_answer: str | None = None
    # The standalone question the agents worked on, when a follow-up was rewritten.
    resolved_question: str | None = None
    # Module 13: the recorded interaction (for feedback) and the automatic
    # quality checks run on this answer.
    interaction_id: uuid.UUID | None = None
    checks: list[dict[str, Any]] = []
    grounding: dict[str, Any] | None = None
