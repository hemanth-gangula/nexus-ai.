from app.agents.supervisor import build_plan


class FakeChatClient:
    def __init__(self, response: str):
        self.response = response
        self.calls = []

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        self.calls.append((system_prompt, user_prompt))
        return self.response


def test_build_plan_returns_empty_when_no_client_configured():
    assert build_plan(None, "What is total revenue?") == []


def test_build_plan_parses_a_clean_json_array():
    client = FakeChatClient('["data_engineer", "business_analyst"]')
    plan = build_plan(client, "What are the KPIs?")
    assert plan == ["data_engineer", "business_analyst"]


def test_build_plan_parses_json_embedded_in_extra_text():
    client = FakeChatClient('Here is the plan:\n["forecasting"]\nThat should do it.')
    plan = build_plan(client, "What will revenue be next quarter?")
    assert plan == ["forecasting"]


def test_build_plan_drops_unknown_agent_names():
    client = FakeChatClient('["business_analyst", "time_traveler", "forecasting"]')
    plan = build_plan(client, "anything")
    assert plan == ["business_analyst", "forecasting"]


def test_build_plan_falls_back_to_keywords_on_unparseable_output():
    client = FakeChatClient("I cannot help with that.")
    plan = build_plan(client, "Forecast next month's revenue please")
    assert "forecasting" in plan


def test_build_plan_empty_array_is_respected_not_treated_as_failure():
    client = FakeChatClient("[]")
    plan = build_plan(client, "hello")
    assert plan == []
