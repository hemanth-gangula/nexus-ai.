from app.observability.checks import evaluate_rag
from app.rag.answering import answer_from_excerpts

EXCERPTS = [
    {"document_id": "d1", "document_name": "revenue.txt", "chunk_index": 0, "page_number": None,
     "text": "Total revenue for Q3 was $5.2 million, up 12% over Q2."},
    {"document_id": "d2", "document_name": "handbook.txt", "chunk_index": 0, "page_number": 2,
     "text": "Employees get 20 days of paid vacation per year."},
]


class RecordingClient:
    def __init__(self, reply: str):
        self.reply = reply
        self.calls: list[tuple[str, str]] = []

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        self.calls.append((system_prompt, user_prompt))
        return self.reply


def test_blocked_without_a_chat_client():
    result = answer_from_excerpts(None, "What was revenue?", EXCERPTS)
    assert result["blocked"] is True
    assert result["blocked_reason"] == "groq_not_configured"
    assert result["answer"] is None


def test_model_is_not_called_when_nothing_was_retrieved():
    client = RecordingClient("should never be used")
    result = answer_from_excerpts(client, "What was revenue?", [])
    assert client.calls == []
    assert result["no_excerpts"] is True
    assert result["answer"] is None


def test_excerpts_go_in_the_user_message_never_the_system_prompt():
    client = RecordingClient("Revenue was $5.2 million [1].")
    answer_from_excerpts(client, "What was revenue?", EXCERPTS)
    system_prompt, user_prompt = client.calls[0]
    assert "5.2 million" not in system_prompt
    assert "5.2 million" in user_prompt
    assert "What was revenue?" in user_prompt


def test_answer_reports_cited_and_fabricated_citations():
    client = RecordingClient("Revenue was $5.2 million [1], see also [4].")
    result = answer_from_excerpts(client, "What was revenue?", EXCERPTS)
    assert result["cited_excerpts"] == [1]
    assert result["invalid_citations"] == [4]


def test_checks_pass_for_a_cited_answer_whose_numbers_come_from_the_excerpts():
    result = answer_from_excerpts(
        RecordingClient("Q3 revenue was $5.2 million, up 12% [1]. Staff get 20 vacation days [2]."),
        "Summarize", EXCERPTS,
    )
    checks, grounding = evaluate_rag(result)
    by_name = {c["name"]: c["passed"] for c in checks}
    assert by_name == {"cites_sources": True, "citations_valid": True, "numbers_traceable": True}
    assert grounding["score"] == 1.0


def test_checks_flag_uncited_answers_and_invented_numbers():
    result = answer_from_excerpts(RecordingClient("Revenue was $7.9 million."), "What was revenue?", EXCERPTS)
    checks, _ = evaluate_rag(result)
    by_name = {c["name"]: c for c in checks}
    assert by_name["cites_sources"]["passed"] is False
    assert by_name["numbers_traceable"]["passed"] is False
    assert "7.9" in by_name["numbers_traceable"]["detail"]


def test_no_checks_when_nothing_was_answered():
    assert evaluate_rag(answer_from_excerpts(None, "q", EXCERPTS)) == ([], None)
    assert evaluate_rag(answer_from_excerpts(RecordingClient("x"), "q", [])) == ([], None)


def test_native_citations_from_the_model_count_as_citations():
    result = answer_from_excerpts(RecordingClient("Revenue was $5.2 million\u30101\u3011."), "Revenue?", EXCERPTS)
    assert result["answer"] == "Revenue was $5.2 million[1]."
    assert result["cited_excerpts"] == [1]
