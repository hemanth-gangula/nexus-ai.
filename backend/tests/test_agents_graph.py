import pandas as pd
import pytest

from app.agents.context import AgentContext
from app.agents.graph import run_agent_graph

COLUMNS = [
    {"name": "region", "inferred_type": "string"},
    {"name": "revenue", "inferred_type": "integer"},
    {"name": "order_date", "inferred_type": "datetime"},
]


def _df():
    return pd.DataFrame(
        {
            "region": ["East", "West", "East", "West"],
            "revenue": [1000, 1000, 1200, 900],
            "order_date": ["2026-09-01", "2026-09-01", "2026-10-01", "2026-10-01"],
        }
    )


class FakeChatClient:
    def __init__(self, responses: list[str]):
        self.responses = list(responses)
        self.calls: list[str] = []

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        self.calls.append(system_prompt[:30])
        return self.responses.pop(0)


async def _no_documents_search(query: str) -> dict:
    return {"query": query, "results": [], "citations": [], "reranked": False}


@pytest.mark.asyncio
async def test_graph_returns_blocked_when_no_client_configured():
    context = AgentContext(df=_df(), columns=COLUMNS, chat_client=None, document_search_fn=_no_documents_search)
    result = await run_agent_graph(context, "What is total revenue?", "org1", "ds1")
    assert result["blocked"] is True
    assert result["final_answer"] is None
    assert result["plan"] == []


@pytest.mark.asyncio
async def test_graph_runs_only_the_planned_agents_in_order():
    fake = FakeChatClient(
        [
            '["business_analyst"]',  # supervisor plan
            "FACTS: revenue data reviewed.\nPREDICTIONS: none.\nASSUMPTIONS: none.\nRECOMMENDATIONS: none.",  # reporting
        ]
    )
    context = AgentContext(df=_df(), columns=COLUMNS, chat_client=fake, document_search_fn=_no_documents_search)
    result = await run_agent_graph(context, "How are regional sales doing?", "org1", "ds1")

    assert result["blocked"] is False
    agent_names = [entry["agent"] for entry in result["execution_log"]]
    assert agent_names == ["supervisor", "business_analyst", "reporting"]
    assert result["business_analyst_result"]["total"] == 4100
    assert "data_engineer_result" not in result  # never ran - not in the plan
    assert "FACTS" in result["final_answer"]


@pytest.mark.asyncio
async def test_graph_runs_multiple_agents_in_the_supervisors_order():
    fake = FakeChatClient(
        [
            '["data_engineer", "forecasting"]',
            "FACTS: ...\nPREDICTIONS: ...\nASSUMPTIONS: ...\nRECOMMENDATIONS: ...",
        ]
    )
    context = AgentContext(df=_df(), columns=COLUMNS, chat_client=fake, document_search_fn=_no_documents_search)
    result = await run_agent_graph(context, "Profile the data and forecast revenue", "org1", "ds1")

    agent_names = [entry["agent"] for entry in result["execution_log"]]
    assert agent_names == ["supervisor", "data_engineer", "forecasting", "reporting"]
    assert result["data_engineer_result"]["row_count"] == 4
    # Only 2 historical periods exist in this fixture - forecasting should
    # gracefully decline rather than produce a misleading prediction.
    assert "note" in result["forecasting_result"]


@pytest.mark.asyncio
async def test_graph_empty_plan_goes_straight_to_reporting():
    fake = FakeChatClient(["[]", "FACTS: nothing requested.\nPREDICTIONS: none.\nASSUMPTIONS: none.\nRECOMMENDATIONS: none."])
    context = AgentContext(df=_df(), columns=COLUMNS, chat_client=fake, document_search_fn=_no_documents_search)
    result = await run_agent_graph(context, "hello", "org1", "ds1")

    agent_names = [entry["agent"] for entry in result["execution_log"]]
    assert agent_names == ["supervisor", "reporting"]


@pytest.mark.asyncio
async def test_graph_with_no_dataset_selected_agents_report_gracefully():
    fake = FakeChatClient(
        ['["data_engineer", "business_analyst"]', "FACTS: no dataset.\nPREDICTIONS: none.\nASSUMPTIONS: none.\nRECOMMENDATIONS: none."]
    )
    context = AgentContext(df=None, columns=[], chat_client=fake, document_search_fn=_no_documents_search)
    result = await run_agent_graph(context, "anything", "org1", None)

    assert result["data_engineer_result"]["note"].startswith("No dataset")
    assert result["business_analyst_result"]["note"].startswith("No dataset")
    statuses = {entry["agent"]: entry["status"] for entry in result["execution_log"]}
    assert statuses["data_engineer"] == "skipped"
    assert statuses["business_analyst"] == "skipped"


REPORT = "FACTS: none.\nPREDICTIONS: none.\nASSUMPTIONS: none.\nRECOMMENDATIONS: none."


def _recorder():
    calls = []

    async def request_workflow_fn(name: str, payload: dict) -> dict:
        calls.append((name, payload))
        return {"execution_id": "exec-1"}

    return calls, request_workflow_fn


@pytest.mark.asyncio
async def test_automation_requests_the_chosen_workflow_and_never_runs_it():
    calls, fn = _recorder()
    fake = FakeChatClient(['["automation"]', '{"workflow": "weekly_report", "reason": "User asked for a PDF report."}', REPORT])
    context = AgentContext(df=_df(), columns=COLUMNS, chat_client=fake, document_search_fn=_no_documents_search, request_workflow_fn=fn)
    result = await run_agent_graph(context, "make me a PDF report of this", "org1", "ds1")

    automation = result["automation_result"]
    assert automation["status"] == "awaiting_approval"
    assert automation["workflow_name"] == "weekly_report" and automation["execution_id"] == "exec-1"
    assert automation["requires_human_approval"] is True
    assert "NOT run yet" in automation["message"]
    assert calls == [("weekly_report", {"requested_by": "ai_agents", "question": "make me a PDF report of this", "dataset_id": "ds1"})]
    assert {e["agent"]: e["status"] for e in result["execution_log"]}["automation"] == "ok"


@pytest.mark.asyncio
async def test_automation_requests_nothing_when_no_workflow_fits():
    calls, fn = _recorder()
    fake = FakeChatClient(['["automation"]', '{"workflow": null, "reason": "Sending emails is not a workflow."}', REPORT])
    context = AgentContext(df=_df(), columns=COLUMNS, chat_client=fake, document_search_fn=_no_documents_search, request_workflow_fn=fn)
    result = await run_agent_graph(context, "send an email to the team", "org1", "ds1")

    assert result["automation_result"]["status"] == "no_match"
    assert "Weekly report" in result["automation_result"]["message"]
    assert calls == []


@pytest.mark.asyncio
async def test_automation_ignores_a_made_up_workflow_and_falls_back_to_keywords():
    calls, fn = _recorder()
    # An unknown name is never used; the request's own words decide.
    fake = FakeChatClient(['["automation"]', '{"workflow": "delete_everything"}', REPORT])
    context = AgentContext(df=_df(), columns=COLUMNS, chat_client=fake, document_search_fn=_no_documents_search, request_workflow_fn=fn)
    result = await run_agent_graph(context, "run the data quality check", "org1", None)
    assert result["automation_result"]["workflow_name"] == "scheduled_dataset_analysis"
    assert calls == [("scheduled_dataset_analysis", {"requested_by": "ai_agents", "question": "run the data quality check"})]

    calls.clear()
    fake = FakeChatClient(['["automation"]', "I can't decide", REPORT])
    context = AgentContext(df=_df(), columns=COLUMNS, chat_client=fake, document_search_fn=_no_documents_search, request_workflow_fn=fn)
    result = await run_agent_graph(context, "do the thing", "org1", None)
    assert result["automation_result"]["status"] == "no_match"
    assert calls == []


@pytest.mark.asyncio
async def test_automation_requests_nothing_for_someone_who_may_not():
    fake = FakeChatClient(['["automation"]', '{"workflow": "weekly_report", "reason": "PDF"}', REPORT])
    context = AgentContext(df=_df(), columns=COLUMNS, chat_client=fake, document_search_fn=_no_documents_search)
    result = await run_agent_graph(context, "make a PDF report", "org1", "ds1")
    assert result["automation_result"]["status"] == "not_allowed"
    assert "analyst" in result["automation_result"]["message"]
    assert "execution_id" not in result["automation_result"]
