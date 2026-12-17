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
