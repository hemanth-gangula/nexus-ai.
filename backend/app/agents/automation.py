"""The automation agent: picks the n8n workflow a request calls for and asks
for it to be run. It never runs anything itself. The request is recorded as
pending approval, exactly like "Request run" on the Automation page, and
only an admin can send it to n8n."""

import json
import re

from app.ai.groq_client import ChatClient
from app.automation.catalog import WORKFLOWS, WorkflowDefinition
from app.observability.tracing import llm_purpose

# "Ask the AI agents" is left out: it would send the question straight back here.
AGENT_WORKFLOWS = ("scheduled_dataset_analysis", "revenue_threshold_alert", "weekly_report")


def available_workflows() -> list[WorkflowDefinition]:
    return [WORKFLOWS[name] for name in AGENT_WORKFLOWS if name in WORKFLOWS]


def _system_prompt(workflows: list[WorkflowDefinition]) -> str:
    lines = "\n".join(f"- {w.name}: {w.title}. {w.description}" for w in workflows)
    return (
        "You choose which automation workflow, if any, a user's request asks to run. Workflows:\n"
        f"{lines}\n\n"
        "Pick one only if the user clearly asks to run, schedule, send or generate something one of these "
        "workflows does. Questions that only ask for analysis need no workflow.\n"
        'Respond with ONLY JSON: {"workflow": "<name>" or null, "reason": "<one short sentence>"}'
    )


_KEYWORDS = (
    ("weekly_report", ("report", "pdf")),
    ("scheduled_dataset_analysis", ("quality", "profile", "profiling")),
    ("revenue_threshold_alert", ("revenue alert", "revenue check", "revenue drop", "revenue threshold")),
)


def _keyword_choice(question: str) -> str | None:
    lowered = question.lower()
    for name, words in _KEYWORDS:
        if any(w in lowered for w in words):
            return name
    return None


def choose_workflow(client: ChatClient, question: str) -> tuple[WorkflowDefinition | None, str]:
    workflows = available_workflows()
    by_name = {w.name: w for w in workflows}
    with llm_purpose("agents.automation"):
        raw = client.complete(_system_prompt(workflows), question).strip()
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    try:
        parsed = json.loads(match.group(0)) if match else None
    except json.JSONDecodeError:
        parsed = None
    if isinstance(parsed, dict):
        name = parsed.get("workflow")
        reason = str(parsed.get("reason") or "")[:300]
        if name is None:
            return None, reason or "The request doesn't ask to run a workflow."
        if name in by_name:
            return by_name[name], reason
    # Unparseable or unknown answer: fall back to plain keywords, never to a guess.
    name = _keyword_choice(question)
    if name and name in by_name:
        return by_name[name], "Matched from the wording of the request."
    return None, "Couldn't match the request to a workflow."
