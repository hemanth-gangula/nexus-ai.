import json
import re

from app.agents.state import ALLOWED_AGENTS
from app.ai.groq_client import ChatClient
from app.observability.tracing import llm_purpose

SUPERVISOR_SYSTEM_PROMPT = (
    "You are the supervisor of a business-analytics agent team. Given a user's question, "
    "decide which specialist agents should run, in order, to answer it. Available agents:\n"
    "- data_engineer: inspects the dataset's schema and data quality\n"
    "- sql_analyst: answers questions needing specific numbers computed from the data via SQL\n"
    "- business_analyst: computes KPIs, trends, and period-over-period comparisons\n"
    "- forecasting: predicts future values when the question asks about the future\n"
    "- rag_research: searches uploaded business documents for supporting context\n"
    "- automation: requests one of the automation workflows (data quality check, revenue alert, "
    "PDF report) for an admin to approve - only if the user explicitly asks to run, schedule, send "
    "or generate something, not just analyze\n\n"
    "Respond with ONLY a JSON array of agent names from the list above, in the order they should "
    "run, e.g. [\"data_engineer\", \"business_analyst\"]. Include only agents actually needed - "
    "do not pad the plan. If nothing fits, respond with []."
)


def _keyword_fallback_plan(question: str) -> list[str]:
    """Used only if the model's output can't be parsed as a valid plan -
    never used when no client is configured at all (that's a hard block,
    not a fallback - see graph.py)."""
    lowered = question.lower()
    plan = ["data_engineer", "business_analyst"]
    if any(w in lowered for w in ("forecast", "predict", "next month", "next quarter", "future")):
        plan.append("forecasting")
    if any(w in lowered for w in ("document", "policy", "report says", "according to")):
        plan.append("rag_research")
    return plan


def build_plan(client: ChatClient | None, question: str) -> list[str]:
    if client is None:
        return []

    with llm_purpose("agents.plan"):
        raw = client.complete(SUPERVISOR_SYSTEM_PROMPT, question).strip()
    match = re.search(r"\[.*\]", raw, re.DOTALL)
    if not match:
        return _keyword_fallback_plan(question)

    try:
        parsed = json.loads(match.group(0))
    except json.JSONDecodeError:
        return _keyword_fallback_plan(question)

    if not isinstance(parsed, list):
        return _keyword_fallback_plan(question)

    plan = [agent for agent in parsed if isinstance(agent, str) and agent in ALLOWED_AGENTS]
    return plan
