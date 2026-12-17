from typing import Any, TypedDict


class ExecutionLogEntry(TypedDict):
    agent: str
    status: str  # "ok" | "error" | "skipped"
    duration_ms: float
    detail: str


class AgentState(TypedDict, total=False):
    question: str
    organization_id: str
    dataset_id: str | None
    plan: list[str]
    plan_index: int
    data_engineer_result: dict | None
    sql_analyst_result: dict | None
    business_analyst_result: dict | None
    forecasting_result: dict | None
    rag_research_result: dict | None
    automation_result: dict | None
    execution_log: list[ExecutionLogEntry]
    final_answer: str | None
    blocked: bool
    blocked_reason: str | None


ALLOWED_AGENTS = [
    "data_engineer",
    "sql_analyst",
    "business_analyst",
    "forecasting",
    "rag_research",
    "automation",
]
