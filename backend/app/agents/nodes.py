import asyncio
import time

from app.agents.context import AgentContext
from app.agents.param_inference import infer_default_kpi_params
from app.agents.state import ALLOWED_AGENTS, AgentState
from app.agents.supervisor import build_plan
from app.analytics.kpi import InvalidMetricColumnError, compute_kpi
from app.ml.forecasting import InsufficientDataError, InvalidColumnError, forecast
from app.profiling.profiler import profile_dataset
from app.observability.tracing import llm_purpose
from app.services.ai_service import AiService


def _timed_entry(agent: str, status: str, detail: str, started_at: float) -> dict:
    return {"agent": agent, "status": status, "duration_ms": round((time.monotonic() - started_at) * 1000, 2), "detail": detail}


def make_supervisor_node(context: AgentContext):
    async def supervisor_node(state: AgentState) -> dict:
        if context.chat_client is None:
            return {"plan": [], "plan_index": 0, "blocked": True, "blocked_reason": "groq_not_configured", "execution_log": []}

        started_at = time.monotonic()
        # LLM calls are blocking HTTP; run them off the event loop so one
        # slow (or rate-limit-waiting) request doesn't stall the server.
        plan = await asyncio.to_thread(build_plan, context.chat_client, state["question"])
        log_entry = _timed_entry("supervisor", "ok", f"plan: {plan}", started_at)
        return {"plan": plan, "plan_index": 0, "blocked": False, "execution_log": [log_entry]}

    return supervisor_node


def make_data_engineer_node(context: AgentContext):
    async def data_engineer_node(state: AgentState) -> dict:
        started_at = time.monotonic()
        if context.df is None:
            result = {"note": "No dataset selected - nothing to inspect."}
            status, detail = "skipped", "no dataset"
        else:
            inferred_types = {c["name"]: c["inferred_type"] for c in context.columns}
            result = profile_dataset(context.df, inferred_types)
            status, detail = "ok", f"profiled {result['row_count']} rows, {result['column_count']} columns"

        log_entry = _timed_entry("data_engineer", status, detail, started_at)
        return {
            "data_engineer_result": result,
            "plan_index": state.get("plan_index", 0) + 1,
            "execution_log": state.get("execution_log", []) + [log_entry],
        }

    return data_engineer_node


def make_sql_analyst_node(context: AgentContext):
    async def sql_analyst_node(state: AgentState) -> dict:
        started_at = time.monotonic()
        if context.df is None:
            result = {"note": "No dataset selected - nothing to query."}
            status, detail = "skipped", "no dataset"
        else:
            service = AiService(context.chat_client)
            result = await asyncio.to_thread(service.ask, context.df, context.columns, state["question"])
            status = "error" if result.get("sql_rejected") or result.get("execution_failed") else "ok"
            detail = result.get("rejection_reason") or result.get("execution_error") or "query executed"

        log_entry = _timed_entry("sql_analyst", status, detail, started_at)
        return {
            "sql_analyst_result": result,
            "plan_index": state.get("plan_index", 0) + 1,
            "execution_log": state.get("execution_log", []) + [log_entry],
        }

    return sql_analyst_node


def make_business_analyst_node(context: AgentContext):
    async def business_analyst_node(state: AgentState) -> dict:
        started_at = time.monotonic()
        if context.df is None:
            result = {"note": "No dataset selected - nothing to analyze."}
            status, detail = "skipped", "no dataset"
        else:
            params = infer_default_kpi_params(context.columns)
            if params["metric_column"] is None:
                result = {"note": "No numeric column available for KPI analysis."}
                status, detail = "skipped", "no numeric column"
            else:
                try:
                    result = compute_kpi(
                        context.df, params["metric_column"], params["groupby_column"], params["date_column"]
                    )
                    status, detail = "ok", f"computed KPIs for '{params['metric_column']}'"
                except InvalidMetricColumnError as exc:
                    result = {"note": str(exc)}
                    status, detail = "error", str(exc)

        log_entry = _timed_entry("business_analyst", status, detail, started_at)
        return {
            "business_analyst_result": result,
            "plan_index": state.get("plan_index", 0) + 1,
            "execution_log": state.get("execution_log", []) + [log_entry],
        }

    return business_analyst_node


def make_forecasting_node(context: AgentContext):
    async def forecasting_node(state: AgentState) -> dict:
        started_at = time.monotonic()
        if context.df is None:
            result = {"note": "No dataset selected - nothing to forecast."}
            status, detail = "skipped", "no dataset"
        else:
            params = infer_default_kpi_params(context.columns)
            if not params["metric_column"] or not params["date_column"]:
                result = {"note": "Forecasting needs both a date column and a numeric column; this dataset doesn't have both."}
                status, detail = "skipped", "missing date or metric column"
            else:
                try:
                    result = forecast(context.df, params["date_column"], params["metric_column"])
                    status, detail = "ok", "forecast generated"
                except (InsufficientDataError, InvalidColumnError) as exc:
                    result = {"note": str(exc)}
                    status, detail = "skipped", str(exc)

        log_entry = _timed_entry("forecasting", status, detail, started_at)
        return {
            "forecasting_result": result,
            "plan_index": state.get("plan_index", 0) + 1,
            "execution_log": state.get("execution_log", []) + [log_entry],
        }

    return forecasting_node


def make_rag_research_node(context: AgentContext):
    async def rag_research_node(state: AgentState) -> dict:
        started_at = time.monotonic()
        result = await context.document_search_fn(state["question"])
        status = "ok" if result.get("results") else "skipped"
        detail = f"{len(result.get('results', []))} excerpts found"

        log_entry = _timed_entry("rag_research", status, detail, started_at)
        return {
            "rag_research_result": result,
            "plan_index": state.get("plan_index", 0) + 1,
            "execution_log": state.get("execution_log", []) + [log_entry],
        }

    return rag_research_node


def make_automation_node(context: AgentContext):
    async def automation_node(state: AgentState) -> dict:
        started_at = time.monotonic()
        # Module 9 (n8n automation) is not yet implemented - this is an
        # honest stub, not a fake success. Per spec, automation actions
        # also require human approval before executing; since there is no
        # automation to execute yet, that checkpoint has nothing to gate.
        result = {
            "status": "not_available",
            "message": "Automation requires Module 9 (n8n integration), which is not yet implemented. No action was taken.",
            "requires_human_approval": True,
        }
        log_entry = _timed_entry("automation", "skipped", "Module 9 not implemented", started_at)
        return {
            "automation_result": result,
            "plan_index": state.get("plan_index", 0) + 1,
            "execution_log": state.get("execution_log", []) + [log_entry],
        }

    return automation_node


REPORTING_SYSTEM_PROMPT = (
    "You synthesize a final answer for a business user from the outputs of several analyst agents. "
    "Structure your answer into four clearly labeled sections: "
    "FACTS (only numbers/values directly present in the agent outputs), "
    "PREDICTIONS (forecasts, clearly labeled as predictions, not facts), "
    "ASSUMPTIONS (anything inferred rather than directly observed), "
    "RECOMMENDATIONS (actionable suggestions). "
    "Never state that a correlation implies causation. If the agent outputs don't contain enough "
    "information to answer the question, say so plainly in FACTS rather than inventing numbers."
)


def make_reporting_node(context: AgentContext):
    async def reporting_node(state: AgentState) -> dict:
        if state.get("blocked"):
            return {"final_answer": None}

        started_at = time.monotonic()
        summary_input = {
            "question": state["question"],
            "data_engineer": state.get("data_engineer_result"),
            "sql_analyst": state.get("sql_analyst_result"),
            "business_analyst": state.get("business_analyst_result"),
            "forecasting": state.get("forecasting_result"),
            "rag_research": state.get("rag_research_result"),
            "automation": state.get("automation_result"),
        }
        with llm_purpose("agents.report"):  # to_thread copies this context into the worker
            final_answer = await asyncio.to_thread(
                context.chat_client.complete, REPORTING_SYSTEM_PROMPT, str(summary_input)
            )
        log_entry = _timed_entry("reporting", "ok", "synthesized final answer", started_at)
        return {"final_answer": final_answer, "execution_log": state.get("execution_log", []) + [log_entry]}

    return reporting_node


def route_next(state: AgentState) -> str:
    plan = state.get("plan", [])
    idx = state.get("plan_index", 0)
    if idx >= len(plan):
        return "reporting"
    next_agent = plan[idx]
    return next_agent if next_agent in ALLOWED_AGENTS else "reporting"
