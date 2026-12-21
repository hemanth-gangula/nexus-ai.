import uuid
from typing import Any

from pydantic import BaseModel


class AgentAskRequest(BaseModel):
    question: str
    dataset_id: str | None = None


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
    # Module 13: the recorded interaction (for feedback) and the automatic
    # quality checks run on this answer.
    interaction_id: uuid.UUID | None = None
    checks: list[dict[str, Any]] = []
    grounding: dict[str, Any] | None = None
