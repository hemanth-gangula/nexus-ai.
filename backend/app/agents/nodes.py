import asyncio
import time

from app.agents.automation import available_workflows, choose_workflow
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
        # Per spec, automation needs human approval: this node only ever
        # *requests* a workflow (recorded as pending approval); an admin
        # decides on the Automation page whether it is sent to n8n.
        workflow, reason = await asyncio.to_thread(choose_workflow, context.chat_client, state["question"])
        available = [w.title for w in available_workflows()]
        if workflow is None:
            result = {
                "status": "no_match",
                "message": f"No workflow matches this request, so nothing was requested. Available: {', '.join(available)}.",
                "reason": reason,
                "requires_human_approval": True,
            }
            log_entry = _timed_entry("automation", "skipped", "no matching workflow", started_at)
        else:
            payload = {"requested_by": "ai_agents", "question": state["question"][:500]}
            if state.get("dataset_id"):
                payload["dataset_id"] = state["dataset_id"]
            result = {
                "workflow_name": workflow.name,
                "workflow_title": workflow.title,
                "reason": reason,
                "payload": payload,
                "requires_human_approval": True,
            }
            if context.request_workflow_fn is None:
                result.update(
                    status="not_allowed",
                    message=f"{context.request_blocked_reason} “{workflow.title}” was not requested and nothing ran.",
                )
                log_entry = _timed_entry("automation", "skipped", "user may not request workflows", started_at)
            else:
                recorded = await context.request_workflow_fn(workflow.name, payload)
                result.update(
                    status="awaiting_approval",
                    execution_id=recorded.get("execution_id"),
                    message=(
                        f"Requested “{workflow.title}”. It has NOT run yet: an admin must approve it on the "
                        "Automation page before anything is sent to n8n."
                    ),
                )
                log_entry = _timed_entry("automation", "ok", f"requested {workflow.name}, awaiting approval", started_at)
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
    "information to answer the question, say so plainly in FACTS rather than inventing numbers. "
    "If the automation agent requested a workflow, say it is waiting for an admin's approval; never "
    "say a workflow ran, was sent or was completed."
)


def _automation_summary(result: dict | None) -> dict | None:
    if not result:
        return None
    return {k: result[k] for k in ("status", "workflow_title", "message") if k in result}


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
            # Only what the user needs: ids and payloads just clutter the answer.
            "automation": _automation_summary(state.get("automation_result")),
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
