"""Saved AI Agents chats."""

import uuid

import pytest

from app.api.v1.agents import _get_chat_client_dependency
from app.main import app
from app.services.agent_chat_service import title_for
from tests.org_helpers import add_member, auth
from tests.test_agents_api import _setup_dataset

ANSWER = "FACTS: East leads.\nPREDICTIONS: none.\nASSUMPTIONS: none.\nRECOMMENDATIONS: none."


class RecordingClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts: list[tuple[str, str]] = []

    def complete(self, system_prompt, user_prompt):
        self.prompts.append((system_prompt, user_prompt))
        return self.responses.pop(0)


async def _ask(async_client, token, org, body, responses):
    client = RecordingClient(responses)
    app.dependency_overrides[_get_chat_client_dependency] = lambda: client
    try:
        r = await async_client.post("/api/v1/agents/ask", headers=auth(token), params={"organization_id": org}, json=body)
    finally:
        app.dependency_overrides.pop(_get_chat_client_dependency, None)
    return r, client


def test_titles_come_from_the_first_question():
    assert title_for("What   was \n revenue?") == "What was revenue?"
    long = title_for("x" * 200)
    assert len(long) == 80 and long.endswith("…")


@pytest.mark.asyncio
async def test_a_chat_is_saved_continued_listed_opened_and_deleted(async_client, tmp_path, monkeypatch):
    token, org, dataset_id = await _setup_dataset(async_client, "agentchat1@example.com", tmp_path, monkeypatch)

    # Without save, nothing is stored (API-key callers such as n8n).
    r, _ = await _ask(async_client, token, org, {"question": "Ping?"}, ['["rag_research"]', ANSWER])
    assert r.status_code == 200 and r.json()["conversation_id"] is None
    assert (await async_client.get("/api/v1/agents/conversations", headers=auth(token), params={"organization_id": org})).json() == []

    r, _ = await _ask(
        async_client, token, org,
        {"question": "What was total revenue by region?", "dataset_id": dataset_id, "save": True},
        ['["business_analyst"]', ANSWER],
    )
    assert r.status_code == 200, r.text
    conv_id = r.json()["conversation_id"]
    assert conv_id

    # Continuing: the saved turns are the history; whatever the client sends as history is ignored.
    r, client = await _ask(
        async_client, token, org,
        {"question": "and the lowest?", "conversation_id": conv_id,
         "history": [{"question": "made up", "answer": "made up"}]},
        ["Which region had the lowest total revenue?", '["business_analyst"]', ANSWER],
    )
    assert r.status_code == 200, r.text
    assert r.json()["conversation_id"] == conv_id
    rewrite_prompt = client.prompts[0][1]
    assert "What was total revenue by region?" in rewrite_prompt and "made up" not in rewrite_prompt

    listed = (await async_client.get("/api/v1/agents/conversations", headers=auth(token), params={"organization_id": org})).json()
    assert [(c["id"], c["title"], c["turn_count"]) for c in listed] == [(conv_id, "What was total revenue by region?", 2)]

    detail = (await async_client.get(f"/api/v1/agents/conversations/{conv_id}", headers=auth(token), params={"organization_id": org})).json()
    turns = detail["turns"]
    assert [t["question"] for t in turns] == ["What was total revenue by region?", "and the lowest?"]
    assert turns[0]["dataset_name"] == "sales.csv" and turns[1]["dataset_id"] is None
    assert turns[0]["result"]["final_answer"] == ANSWER
    assert turns[1]["result"]["resolved_question"] == "Which region had the lowest total revenue?"
    assert [e["agent"] for e in turns[0]["result"]["execution_log"]] == ["supervisor", "business_analyst", "reporting"]
    assert turns[0]["result"]["interaction_id"]

    r = await async_client.delete(f"/api/v1/agents/conversations/{conv_id}", headers=auth(token), params={"organization_id": org})
    assert r.status_code == 204
    assert (await async_client.get(f"/api/v1/agents/conversations/{conv_id}", headers=auth(token), params={"organization_id": org})).status_code == 404


@pytest.mark.asyncio
async def test_chats_are_private_to_their_owner(async_client, tmp_path, monkeypatch):
    owner, org, _ = await _setup_dataset(async_client, "agentchat2@example.com", tmp_path, monkeypatch)
    r, _ = await _ask(async_client, owner, org, {"question": "Private question", "save": True}, ['["rag_research"]', ANSWER])
    conv_id = r.json()["conversation_id"]

    # Another member, even an admin, can't list, open, continue or delete it.
    admin = await add_member(async_client, owner, org, "agentchat2-admin@example.com", "admin")
    params = {"organization_id": org}
    assert (await async_client.get("/api/v1/agents/conversations", headers=auth(admin), params=params)).json() == []
    assert (await async_client.get(f"/api/v1/agents/conversations/{conv_id}", headers=auth(admin), params=params)).status_code == 404
    assert (await async_client.delete(f"/api/v1/agents/conversations/{conv_id}", headers=auth(admin), params=params)).status_code == 404
    r, client = await _ask(async_client, admin, org, {"question": "more", "conversation_id": conv_id}, [])
    assert r.status_code == 404 and client.prompts == []

    unknown = uuid.uuid4()
    assert (await async_client.get(f"/api/v1/agents/conversations/{unknown}", headers=auth(owner), params=params)).status_code == 404
