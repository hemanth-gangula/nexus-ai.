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


@pytest.mark.asyncio
async def test_graph_automation_node_is_an_honest_stub_not_a_fake_success():
    fake = FakeChatClient(['["automation"]', "FACTS: automation unavailable.\nPREDICTIONS: none.\nASSUMPTIONS: none.\nRECOMMENDATIONS: none."])
    context = AgentContext(df=_df(), columns=COLUMNS, chat_client=fake, document_search_fn=_no_documents_search)
    result = await run_agent_graph(context, "send an email to the team", "org1", "ds1")

    assert result["automation_result"]["status"] == "not_available"
    assert result["automation_result"]["requires_human_approval"] is True
