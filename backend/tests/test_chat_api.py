import json

import pytest

from app.api.v1.chat import _get_chat_client_dependency
from app.main import app
from tests.test_ai_api import _setup_dataset

CSV_WITH_DUPLICATES = b"region,revenue\nEast,100\nWest,200\nEast,100\nNorth,\n"


class ScriptedClient:
    """Returns the scripted replies in order and keeps every prompt it saw."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts = []

    def complete(self, system_prompt, user_prompt):
        self.prompts.append((system_prompt, user_prompt))
        return self.replies.pop(0)


@pytest.fixture()
def use_client():
    def _use(client):
        app.dependency_overrides[_get_chat_client_dependency] = lambda: client
        return client

    yield _use
    app.dependency_overrides.pop(_get_chat_client_dependency, None)


def _h(token):
    return {"Authorization": f"Bearer {token}"}


async def _send(client, token, org_id, dataset_id, message, conversation_id=None):
    body = {"message": message}
    if conversation_id:
        body["conversation_id"] = conversation_id
    return await client.post(
        f"/api/v1/chat/datasets/{dataset_id}/messages", headers=_h(token), params={"organization_id": org_id}, json=body
    )


async def _upload(async_client, token, org_id, content):
    r = await async_client.post(
        "/api/v1/ingestion/upload", headers=_h(token), data={"organization_id": org_id},
        files={"file": ("dupes.csv", content, "text/csv")},
    )
    return r.json()["dataset"]["id"]


@pytest.mark.asyncio
async def test_question_is_answered_with_rows_and_saved(async_client, tmp_path, monkeypatch, use_client):
    token, org_id, dataset_id = await _setup_dataset(async_client, "chat1@example.com", tmp_path, monkeypatch)
    use_client(ScriptedClient([
        json.dumps({"intent": "question", "question": "Total revenue by region"}),
        "SELECT region, SUM(revenue) AS total FROM dataset GROUP BY region ORDER BY total DESC",
        "East leads with 250.",
    ]))
    r = await _send(async_client, token, org_id, dataset_id, "revenue by region?")
    assert r.status_code == 200
    user_msg, reply = r.json()["messages"]
    assert user_msg["role"] == "user" and user_msg["content"] == "revenue by region?"
    assert reply["kind"] == "answer"
    assert reply["content"] == "East leads with 250."
    assert reply["data"]["rows"][0] == {"region": "East", "total": 250}
    assert reply["interaction_id"]

    conversation_id = r.json()["conversation"]["id"]
    assert r.json()["conversation"]["title"] == "revenue by region?"
    history = await async_client.get(
        f"/api/v1/chat/conversations/{conversation_id}/messages", headers=_h(token), params={"organization_id": org_id}
    )
    assert [m["role"] for m in history.json()] == ["user", "assistant"]


@pytest.mark.asyncio
async def test_follow_up_sends_earlier_messages_to_the_planner(async_client, tmp_path, monkeypatch, use_client):
    token, org_id, dataset_id = await _setup_dataset(async_client, "chat2@example.com", tmp_path, monkeypatch)
    use_client(ScriptedClient([
        json.dumps({"intent": "question", "question": "Total revenue"}),
        "SELECT SUM(revenue) AS total FROM dataset",
        "Total is 450.",
    ]))
    first = await _send(async_client, token, org_id, dataset_id, "total revenue")
    conversation_id = first.json()["conversation"]["id"]

    client = use_client(ScriptedClient([
        json.dumps({"intent": "question", "question": "Total revenue for East"}),
        "SELECT SUM(revenue) AS total FROM dataset WHERE region = 'East'",
        "East is 250.",
    ]))
    second = await _send(async_client, token, org_id, dataset_id, "only East", conversation_id)
    assert second.json()["messages"][1]["content"] == "East is 250."
    planner_user_prompt = client.prompts[0][1]
    assert "total revenue" in planner_user_prompt and "Total is 450." in planner_user_prompt
    assert "SUM(revenue)" in planner_user_prompt


@pytest.mark.asyncio
async def test_change_is_previewed_and_only_applied_on_request(async_client, tmp_path, monkeypatch, use_client):
    token, org_id, _ = await _setup_dataset(async_client, "chat3@example.com", tmp_path, monkeypatch)
    dataset_id = await _upload(async_client, token, org_id, CSV_WITH_DUPLICATES)
    use_client(ScriptedClient([
        json.dumps({"intent": "change", "summary": "Drop West", "steps": [{"type": "filter_rows", "params": {"column": "region", "operator": "ne", "value": "West"}}]}),
    ]))
    r = await _send(async_client, token, org_id, dataset_id, "Drop the West rows")
    proposal = r.json()["messages"][1]
    assert proposal["kind"] == "change" and proposal["status"] == "proposed"
    # The upload left the duplicate East row out, so the dataset has 3 rows.
    assert proposal["data"]["row_count_before"] == 3 and proposal["data"]["row_count_after"] == 2
    # The preview row with a missing revenue is stored as null, not NaN.
    assert any(row["revenue"] is None for row in proposal["data"]["preview_rows"])

    datasets_before = await async_client.get("/api/v1/ingestion/datasets", headers=_h(token), params={"organization_id": org_id})
    applied = await async_client.post(
        f"/api/v1/chat/messages/{proposal['id']}/apply", headers=_h(token), params={"organization_id": org_id}
    )
    assert applied.status_code == 200
    assert applied.json()["message"]["status"] == "applied"
    new_dataset = applied.json()["dataset"]
    assert new_dataset["row_count"] == 2 and new_dataset["name"].endswith("(cleaned)")
    assert applied.json()["message"]["data"]["result_dataset_id"] == new_dataset["id"]

    datasets_after = await async_client.get("/api/v1/ingestion/datasets", headers=_h(token), params={"organization_id": org_id})
    assert len(datasets_after.json()) == len(datasets_before.json()) + 1  # original kept

    again = await async_client.post(
        f"/api/v1/chat/messages/{proposal['id']}/apply", headers=_h(token), params={"organization_id": org_id}
    )
    assert again.status_code == 409


@pytest.mark.asyncio
async def test_cancelled_change_cannot_be_applied(async_client, tmp_path, monkeypatch, use_client):
    token, org_id, dataset_id = await _setup_dataset(async_client, "chat4@example.com", tmp_path, monkeypatch)
    use_client(ScriptedClient([
        json.dumps({"intent": "change", "summary": "Keep East", "steps": [{"type": "filter_rows", "params": {"column": "region", "operator": "eq", "value": "East"}}]}),
    ]))
    proposal = (await _send(async_client, token, org_id, dataset_id, "keep only East")).json()["messages"][1]
    assert proposal["data"]["row_count_after"] == 2
    cancelled = await async_client.post(
        f"/api/v1/chat/messages/{proposal['id']}/cancel", headers=_h(token), params={"organization_id": org_id}
    )
    assert cancelled.json()["status"] == "cancelled"
    applied = await async_client.post(
        f"/api/v1/chat/messages/{proposal['id']}/apply", headers=_h(token), params={"organization_id": org_id}
    )
    assert applied.status_code == 409


@pytest.mark.asyncio
async def test_unknown_step_or_column_never_becomes_a_proposal(async_client, tmp_path, monkeypatch, use_client):
    token, org_id, dataset_id = await _setup_dataset(async_client, "chat5@example.com", tmp_path, monkeypatch)
    use_client(ScriptedClient([
        json.dumps({"intent": "change", "steps": [{"type": "drop_table", "params": {}}]}),
        json.dumps({"intent": "change", "steps": [{"type": "fill_missing", "params": {"column": "profit", "strategy": "mean"}}]}),
    ]))
    unsupported = (await _send(async_client, token, org_id, dataset_id, "drop the table")).json()["messages"][1]
    assert unsupported["kind"] == "reply" and unsupported["status"] is None
    bad_column = (await _send(async_client, token, org_id, dataset_id, "fill profit")).json()["messages"][1]
    assert bad_column["kind"] == "error" and "profit" in bad_column["content"]


@pytest.mark.asyncio
async def test_unparseable_plan_falls_back_to_a_question(async_client, tmp_path, monkeypatch, use_client):
    token, org_id, dataset_id = await _setup_dataset(async_client, "chat6@example.com", tmp_path, monkeypatch)
    use_client(ScriptedClient(["not json at all", "SELECT COUNT(*) AS n FROM dataset", "There are 3 rows."]))
    reply = (await _send(async_client, token, org_id, dataset_id, "how many rows")).json()["messages"][1]
    assert reply["kind"] == "answer" and reply["data"]["rows"] == [{"n": 3}]


@pytest.mark.asyncio
async def test_unsafe_sql_is_reported_not_run(async_client, tmp_path, monkeypatch, use_client):
    token, org_id, dataset_id = await _setup_dataset(async_client, "chat7@example.com", tmp_path, monkeypatch)
    use_client(ScriptedClient([json.dumps({"intent": "question", "question": "x"}), "DELETE FROM dataset"]))
    reply = (await _send(async_client, token, org_id, dataset_id, "delete everything via sql")).json()["messages"][1]
    assert reply["kind"] == "error" and "safe query" in reply["content"]


@pytest.mark.asyncio
async def test_without_groq_the_chat_says_so(async_client, tmp_path, monkeypatch, use_client):
    token, org_id, dataset_id = await _setup_dataset(async_client, "chat8@example.com", tmp_path, monkeypatch)
    app.dependency_overrides[_get_chat_client_dependency] = lambda: None
    reply = (await _send(async_client, token, org_id, dataset_id, "hi")).json()["messages"][1]
    assert reply["kind"] == "error" and "GROQ_API_KEY" in reply["content"]


@pytest.mark.asyncio
async def test_conversations_are_private_and_viewers_cannot_apply(async_client, tmp_path, monkeypatch, use_client):
    from tests.org_helpers import add_member, auth

    token, org_id, dataset_id = await _setup_dataset(async_client, "chat9@example.com", tmp_path, monkeypatch)
    use_client(ScriptedClient([
        json.dumps({"intent": "change", "summary": "dedupe", "steps": [{"type": "drop_duplicate_rows", "params": {}}]}),
        json.dumps({"intent": "reply", "message": "Hello"}),
    ]))
    owner_reply = (await _send(async_client, token, org_id, dataset_id, "dedupe")).json()
    conversation_id = owner_reply["conversation"]["id"]
    proposal_id = owner_reply["messages"][1]["id"]

    viewer_token = await add_member(async_client, token, org_id, "chat9-viewer@example.com", "viewer")
    hidden = await async_client.get(
        f"/api/v1/chat/conversations/{conversation_id}/messages", headers=auth(viewer_token), params={"organization_id": org_id}
    )
    assert hidden.status_code == 404
    listed = await async_client.get(
        f"/api/v1/chat/datasets/{dataset_id}/conversations", headers=auth(viewer_token), params={"organization_id": org_id}
    )
    assert listed.json() == []
    forbidden = await async_client.post(
        f"/api/v1/chat/messages/{proposal_id}/apply", headers=auth(viewer_token), params={"organization_id": org_id}
    )
    assert forbidden.status_code == 403
    # A viewer can still chat.
    viewer_reply = (await _send(async_client, viewer_token, org_id, dataset_id, "hello")).json()
    assert viewer_reply["messages"][1]["content"] == "Hello"


@pytest.mark.asyncio
async def test_suggestions_use_the_real_columns(async_client, tmp_path, monkeypatch):
    token, org_id, _ = await _setup_dataset(async_client, "chat10@example.com", tmp_path, monkeypatch)
    dataset_id = await _upload(async_client, token, org_id, CSV_WITH_DUPLICATES)
    r = await async_client.get(
        f"/api/v1/chat/datasets/{dataset_id}/suggestions", headers=_h(token), params={"organization_id": org_id}
    )
    texts = [s["text"] for s in r.json()]
    # The upload already left the duplicate row out, so there's nothing to remove.
    assert "Remove duplicate rows" not in texts
    assert "Fill missing revenue values with the median" in texts
    assert "Top 5 region by total revenue" in texts
