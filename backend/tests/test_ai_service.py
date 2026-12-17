import pandas as pd
import pytest

from app.services.ai_service import AiService

COLUMNS = [
    {"name": "region", "inferred_type": "string"},
    {"name": "revenue", "inferred_type": "integer"},
]


class FakeChatClient:
    """Deterministic stand-in for the real Groq client - returns canned
    responses by call order, so service-layer logic (validation routing,
    explanation flow) is fully testable with zero network calls."""

    def __init__(self, responses: list[str]):
        self.responses = list(responses)
        self.calls: list[tuple[str, str]] = []

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        self.calls.append((system_prompt, user_prompt))
        return self.responses.pop(0)


@pytest.fixture()
def df():
    return pd.DataFrame({"region": ["East", "West", "East"], "revenue": [100, 200, 150]})


def test_ask_returns_blocked_when_no_client_configured(df):
    service = AiService(client=None)
    result = service.ask(df, COLUMNS, "What is total revenue?")
    assert result["blocked"] is True
    assert result["blocked_reason"] == "groq_not_configured"


def test_ask_happy_path_executes_and_explains(df):
    fake = FakeChatClient(
        [
            "SELECT region, SUM(revenue) AS total FROM dataset GROUP BY region",
            "East leads with 250 in total revenue, ahead of West at 200.",
        ]
    )
    service = AiService(client=fake)
    result = service.ask(df, COLUMNS, "Which region has the most revenue?")

    assert result["blocked"] is False
    assert result["sql_rejected"] is False
    assert result["row_count"] == 2
    assert result["explanation"].startswith("East leads")
    assert len(fake.calls) == 2  # one SQL-gen call, one explanation call


def test_ask_rejects_unsafe_sql_from_the_model_without_executing_it(df):
    fake = FakeChatClient(["DELETE FROM dataset"])
    service = AiService(client=fake)
    result = service.ask(df, COLUMNS, "Delete everything")

    assert result["sql_rejected"] is True
    assert "Disallowed" in result["rejection_reason"] or "SELECT" in result["rejection_reason"]
    assert result["rows"] is None
    # Only one call was made - we never asked for an explanation of a query
    # that was never allowed to run.
    assert len(fake.calls) == 1


def test_ask_rejects_query_against_unauthorized_table(df):
    fake = FakeChatClient(["SELECT * FROM users"])
    service = AiService(client=fake)
    result = service.ask(df, COLUMNS, "Show me all users")
    assert result["sql_rejected"] is True


def test_ask_strips_markdown_fences_before_validating(df):
    fake = FakeChatClient(
        [
            "```sql\nSELECT region FROM dataset\n```",
            "Here are the regions.",
        ]
    )
    service = AiService(client=fake)
    result = service.ask(df, COLUMNS, "List regions")
    assert result["sql_rejected"] is False
    assert result["row_count"] == 3


def test_ask_handles_insufficient_data_response_gracefully(df):
    fake = FakeChatClient(
        [
            "SELECT 'insufficient data to answer this question' AS note",
            "There isn't enough data in this dataset to answer that question.",
        ]
    )
    service = AiService(client=fake)
    result = service.ask(df, COLUMNS, "What will the stock price be tomorrow?")
    assert result["sql_rejected"] is False
    assert result["rows"][0]["note"] == "insufficient data to answer this question"
