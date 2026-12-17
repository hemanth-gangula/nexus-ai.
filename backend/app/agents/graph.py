from langgraph.graph import END, StateGraph

from app.agents.context import AgentContext
from app.agents.nodes import (
    make_automation_node,
    make_business_analyst_node,
    make_data_engineer_node,
    make_forecasting_node,
    make_rag_research_node,
    make_reporting_node,
    make_sql_analyst_node,
    make_supervisor_node,
    route_next,
)
from app.agents.state import AgentState

_AGENT_NODE_FACTORIES = {
    "data_engineer": make_data_engineer_node,
    "sql_analyst": make_sql_analyst_node,
    "business_analyst": make_business_analyst_node,
    "forecasting": make_forecasting_node,
    "rag_research": make_rag_research_node,
    "automation": make_automation_node,
}


def build_agent_graph(context: AgentContext):
    graph = StateGraph(AgentState)
    graph.add_node("supervisor", make_supervisor_node(context))
    for name, factory in _AGENT_NODE_FACTORIES.items():
        graph.add_node(name, factory(context))
    graph.add_node("reporting", make_reporting_node(context))

    graph.set_entry_point("supervisor")

    routing_map = {name: name for name in _AGENT_NODE_FACTORIES} | {"reporting": "reporting"}
    graph.add_conditional_edges("supervisor", route_next, routing_map)
    for name in _AGENT_NODE_FACTORIES:
        graph.add_conditional_edges(name, route_next, routing_map)

    graph.add_edge("reporting", END)

    return graph.compile()


async def run_agent_graph(context: AgentContext, question: str, organization_id: str, dataset_id: str | None) -> dict:
    compiled = build_agent_graph(context)
    initial_state: AgentState = {
        "question": question,
        "organization_id": organization_id,
        "dataset_id": dataset_id,
        "plan": [],
        "plan_index": 0,
        "execution_log": [],
        "blocked": False,
        "blocked_reason": None,
    }
    return await compiled.ainvoke(initial_state)
