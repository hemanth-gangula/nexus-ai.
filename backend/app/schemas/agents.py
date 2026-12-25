import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class AgentTurn(BaseModel):
    """An earlier question and answer in the same chat, for follow-ups."""

    question: str = Field(max_length=2000)
    answer: str = Field("", max_length=8000)


class AgentAskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    dataset_id: str | None = None
    # Saved chats: continue this one (its turns become the history), or with
    # save=true start a new one. Without either nothing is stored, as for
    # API-key callers such as n8n.
    conversation_id: uuid.UUID | None = None
    save: bool = False
    # Earlier turns for an unsaved chat, oldest first. Ignored with conversation_id.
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
    # The saved chat this turn was added to, if any.
    conversation_id: uuid.UUID | None = None
    # Module 13: the recorded interaction (for feedback) and the automatic
    # quality checks run on this answer.
    interaction_id: uuid.UUID | None = None
    checks: list[dict[str, Any]] = []
    grounding: dict[str, Any] | None = None


class AgentConversationOut(BaseModel):
    id: uuid.UUID
    title: str
    turn_count: int
    created_at: datetime
    updated_at: datetime


class AgentTurnOut(BaseModel):
    id: uuid.UUID
    question: str
    dataset_id: uuid.UUID | None
    dataset_name: str | None
    created_at: datetime
    result: AgentAskResponseOut


class AgentConversationDetailOut(AgentConversationOut):
    turns: list[AgentTurnOut]
