"""Follow-up questions in the agents chat."""

import pytest

from app.agents.followup import build_rewrite_prompt, standalone_question
from app.api.v1.agents import _get_chat_client_dependency
from app.main import app
from tests.test_agents_api import _setup_dataset


class RecordingClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts: list[tuple[str, str]] = []

    def complete(self, system_prompt, user_prompt):
        self.prompts.append((system_prompt, user_prompt))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


HISTORY = [{"question": "What was total revenue by region?", "answer": "FACTS: East 2200, West 1700."}]


def test_no_history_means_no_model_call():
    client = RecordingClient([])
    assert standalone_question(client, [], "What was revenue?") == "What was revenue?"
    assert client.prompts == []
    assert standalone_question(None, HISTORY, "and West?") == "and West?"


def test_follow_up_is_rewritten_from_the_conversation():
    client = RecordingClient(['"What was total revenue for the West region?"'])
    assert standalone_question(client, HISTORY, "and West?") == "What was total revenue for the West region?"
    system, user = client.prompts[0]
    assert "standalone" in system
    assert "<turn>\nUser: What was total revenue by region?" in user and user.endswith("Latest message: and West?")


def test_unusable_rewrites_fall_back_to_the_original():
    for bad in ["", "Sure!\nHere is the question: ...", "x" * 1001, RuntimeError("model down")]:
        assert standalone_question(RecordingClient([bad]), HISTORY, "and West?") == "and West?"


def test_only_the_last_three_turns_are_sent_and_long_answers_are_cut():
    history = [{"question": f"q{i}", "answer": "a" * 5000} for i in range(5)]
    prompt = build_rewrite_prompt(history, "next")
    assert "q0" not in prompt and "q1" not in prompt and "q4" in prompt
    assert "a" * 1501 not in prompt


@pytest.mark.asyncio
async def test_api_runs_the_agents_on_the_rewritten_question(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup_dataset(async_client, "agentfollow@example.com", tmp_path, monkeypatch)
    client = RecordingClient([
        "What is total revenue for the West region?",  # rewrite
        '["business_analyst"]',  # supervisor plan
        "FACTS: West revenue reviewed.\nPREDICTIONS: none.\nASSUMPTIONS: none.\nRECOMMENDATIONS: none.",
    ])
    app.dependency_overrides[_get_chat_client_dependency] = lambda: client
    try:
        r = await async_client.post(
            "/api/v1/agents/ask", headers={"Authorization": f"Bearer {token}"}, params={"organization_id": org_id},
            json={"question": "and West?", "dataset_id": dataset_id, "history": HISTORY},
        )
        plain = await async_client.post(
            "/api/v1/agents/ask", headers={"Authorization": f"Bearer {token}"}, params={"organization_id": org_id},
            json={"question": "x" * 2001, "dataset_id": dataset_id},
        )
    finally:
        del app.dependency_overrides[_get_chat_client_dependency]
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["resolved_question"] == "What is total revenue for the West region?"
    # The supervisor planned from the rewritten question, not "and West?".
    assert client.prompts[1][1] == "What is total revenue for the West region?"
    assert plain.status_code == 422


@pytest.mark.asyncio
async def test_resolved_question_is_empty_without_history(async_client, tmp_path, monkeypatch):
    token, org_id, dataset_id = await _setup_dataset(async_client, "agentfollow2@example.com", tmp_path, monkeypatch)
    client = RecordingClient([
        '["business_analyst"]',
        "FACTS: ok.\nPREDICTIONS: none.\nASSUMPTIONS: none.\nRECOMMENDATIONS: none.",
    ])
    app.dependency_overrides[_get_chat_client_dependency] = lambda: client
    try:
        r = await async_client.post(
            "/api/v1/agents/ask", headers={"Authorization": f"Bearer {token}"}, params={"organization_id": org_id},
            json={"question": "How is revenue?", "dataset_id": dataset_id},
        )
    finally:
        del app.dependency_overrides[_get_chat_client_dependency]
    assert r.status_code == 200
    assert r.json()["resolved_question"] is None
    assert len(client.prompts) == 2  # no rewrite call
