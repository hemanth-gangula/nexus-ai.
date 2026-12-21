import pytest

from app.ai.groq_client import AIQuotaExceededError
from app.api.v1.agents import _get_chat_client_dependency as agents_client_dep
from app.api.v1.ai import _get_chat_client_dependency as ai_client_dep
from app.api.v1.ai_observability import _get_chat_client_dependency as obs_client_dep
from app.main import app
from tests.eval_fakes import ScriptedClient
from tests.org_helpers import add_member, auth, register, upload_csv


class SequenceClient:
    def __init__(self, responses):
        self.responses = list(responses)

    def complete(self, system_prompt, user_prompt):
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


@pytest.fixture()
def uploads(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))


@pytest.fixture()
def use_client():
    def _set(client, dep=ai_client_dep):
        app.dependency_overrides[dep] = lambda: client

    yield _set
    for dep in (ai_client_dep, agents_client_dep, obs_client_dep):
        app.dependency_overrides.pop(dep, None)


async def _ask(client, token, org, dataset_id, question="What is total revenue?"):
    return await client.post(
        f"/api/v1/ai/datasets/{dataset_id}/ask", headers=auth(token), params={"organization_id": org},
        json={"question": question},
    )


async def _setup(async_client, prefix):
    owner, org = await register(async_client, f"{prefix}-owner@example.com")
    dataset_id = (await upload_csv(async_client, owner, org)).json()["dataset"]["id"]
    return owner, org, dataset_id


@pytest.mark.asyncio
async def test_ask_records_interaction_with_checks_and_returns_them(async_client, uploads, use_client):
    owner, org, ds = await _setup(async_client, "obs1")
    use_client(SequenceClient(["SELECT SUM(revenue) AS total FROM dataset", "Total revenue is 450."]))
    r = await _ask(async_client, owner, org, ds)
    assert r.status_code == 200
    body = r.json()
    assert body["interaction_id"]
    assert {c["name"]: c["passed"] for c in body["checks"]} == {
        "sql_passed_safety_validation": True, "sql_executed": True, "result_not_empty": True, "numbers_traceable": True,
    }

    detail = await async_client.get(
        f"/api/v1/ai-observability/interactions/{body['interaction_id']}", headers=auth(owner),
        params={"organization_id": org},
    )
    assert detail.status_code == 200
    d = detail.json()
    assert d["outcome"] == "answered"
    assert d["checks_passed"] is True
    assert d["groundedness_score"] == 1.0
    assert [c["purpose"] for c in d["llm_calls"]] == ["nl_sql.generate_sql", "nl_sql.explain"]
    assert d["llm_calls"][0]["model"] == "SequenceClient"


@pytest.mark.asyncio
async def test_hallucinated_answer_is_flagged(async_client, uploads, use_client):
    owner, org, ds = await _setup(async_client, "obs2")
    use_client(SequenceClient(["SELECT SUM(revenue) FROM dataset", "Revenue is 450, double last year's 225,000."]))
    body = (await _ask(async_client, owner, org, ds)).json()
    grounding = body["grounding"]
    assert grounding["untraceable"] == ["225,000"]
    flagged = await async_client.get(
        "/api/v1/ai-observability/interactions", headers=auth(owner), params={"organization_id": org, "flagged": True}
    )
    assert flagged.json()["total"] == 1


@pytest.mark.asyncio
async def test_quota_exhaustion_returns_429_and_is_recorded(async_client, uploads, use_client):
    owner, org, ds = await _setup(async_client, "obs3")
    use_client(SequenceClient([AIQuotaExceededError(3600, ["a", "b"])]))
    r = await _ask(async_client, owner, org, ds)
    assert r.status_code == 429
    assert "Try again in 60 minutes" in r.json()["detail"]
    assert r.headers["retry-after"] == "3600"
    page = await async_client.get(
        "/api/v1/ai-observability/interactions", headers=auth(owner), params={"organization_id": org}
    )
    item = page.json()["items"][0]
    assert item["outcome"] == "rate_limited"
    assert item["llm_call_count"] == 1


@pytest.mark.asyncio
async def test_agents_interaction_is_recorded(async_client, uploads, use_client):
    owner, org, ds = await _setup(async_client, "obs4")
    use_client(
        SequenceClient(['["sql_analyst"]', "SELECT SUM(revenue) AS t FROM dataset", "It is 450.",
                        "FACTS: 450.\nPREDICTIONS: n/a\nASSUMPTIONS: n/a\nRECOMMENDATIONS: n/a"]),
        agents_client_dep,
    )
    r = await async_client.post(
        "/api/v1/agents/ask", headers=auth(owner), params={"organization_id": org},
        json={"question": "How much revenue?", "dataset_id": ds},
    )
    assert r.status_code == 200
    body = r.json()
    assert all(c["passed"] for c in body["checks"])
    detail = (await async_client.get(
        f"/api/v1/ai-observability/interactions/{body['interaction_id']}", headers=auth(owner),
        params={"organization_id": org},
    )).json()
    assert detail["kind"] == "agents"
    assert [c["purpose"] for c in detail["llm_calls"]] == [
        "agents.plan", "nl_sql.generate_sql", "nl_sql.explain", "agents.report",
    ]


@pytest.mark.asyncio
async def test_only_the_asker_rates_and_others_cannot_see_it(async_client, uploads, use_client):
    owner, org, ds = await _setup(async_client, "obs5")
    analyst = await add_member(async_client, owner, org, "obs5-analyst@example.com", "analyst")
    use_client(SequenceClient(["SELECT SUM(revenue) FROM dataset", "It is 450."]))
    interaction_id = (await _ask(async_client, analyst, org, ds)).json()["interaction_id"]
    url = f"/api/v1/ai-observability/interactions/{interaction_id}"

    rate = await async_client.post(f"{url}/feedback", headers=auth(analyst), params={"organization_id": org},
                                   json={"rating": -1, "comment": "wrong period"})
    assert rate.status_code == 200
    assert rate.json()["feedback_rating"] == -1

    # The owner (admin+) can read it but not rate someone else's answer.
    assert (await async_client.get(url, headers=auth(owner), params={"organization_id": org})).status_code == 200
    r = await async_client.post(f"{url}/feedback", headers=auth(owner), params={"organization_id": org}, json={"rating": 1})
    assert r.status_code == 404

    viewer = await add_member(async_client, owner, org, "obs5-viewer@example.com", "viewer")
    assert (await async_client.get(url, headers=auth(viewer), params={"organization_id": org})).status_code == 404
    bad = await async_client.post(f"{url}/feedback", headers=auth(analyst), params={"organization_id": org}, json={"rating": 5})
    assert bad.status_code == 422


@pytest.mark.asyncio
async def test_summary_is_admin_only_and_aggregates(async_client, uploads, use_client):
    owner, org, ds = await _setup(async_client, "obs6")
    use_client(SequenceClient([
        "SELECT SUM(revenue) FROM dataset", "It is 450.",
        "DROP TABLE dataset",
        "SELECT SUM(revenue) FROM dataset", "It is 9,999.",
    ]))
    for _ in range(3):
        await _ask(async_client, owner, org, ds)
    interactions = (await async_client.get(
        "/api/v1/ai-observability/interactions", headers=auth(owner), params={"organization_id": org}
    )).json()["items"]
    await async_client.post(
        f"/api/v1/ai-observability/interactions/{interactions[-1]['id']}/feedback", headers=auth(owner),
        params={"organization_id": org}, json={"rating": 1},
    )

    s = (await async_client.get("/api/v1/ai-observability/summary", headers=auth(owner),
                                params={"organization_id": org, "days": 7})).json()
    assert s["interactions"]["total"] == 3
    assert s["interactions"]["by_outcome"] == {"answered": 2, "sql_rejected": 1}
    assert s["quality"]["flagged"] == 2  # rejected SQL + untraceable 9,999
    assert s["quality"]["checks_pass_rate"] == round(1 / 3, 4)
    assert s["feedback"] == {"rated": 1, "helpful": 1, "not_helpful": 0, "helpful_rate": 1.0}
    assert s["llm"]["calls"] == 5
    assert {p["purpose"] for p in s["llm"]["by_purpose"]} == {"nl_sql.generate_sql", "nl_sql.explain"}
    assert len(s["daily"]) == 7
    assert s["daily"][-1]["interactions"] == 3

    analyst = await add_member(async_client, owner, org, "obs6-analyst@example.com", "analyst")
    r = await async_client.get("/api/v1/ai-observability/summary", headers=auth(analyst), params={"organization_id": org})
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_eval_run_is_stored_with_results(async_client, use_client):
    owner, org = await register(async_client, "obs7-owner@example.com")
    use_client(ScriptedClient(), obs_client_dep)
    r = await async_client.post("/api/v1/ai-observability/eval-runs", headers=auth(owner), params={"organization_id": org})
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["status"] == "completed"
    assert (run["case_count"], run["passed_count"]) == (11, 11)
    assert run["metrics"]["accuracy"] == 1.0
    assert len(run["results"]) == 11
    assert run["results"][0]["expected"]["rows"] == [[11201.5]]

    listed = await async_client.get("/api/v1/ai-observability/eval-runs", headers=auth(owner), params={"organization_id": org})
    assert [x["id"] for x in listed.json()] == [run["id"]]
    # Evaluation calls are kept out of the production summary.
    s = (await async_client.get("/api/v1/ai-observability/summary", headers=auth(owner),
                                params={"organization_id": org})).json()
    assert s["llm"]["calls"] == 0
    audit = (await async_client.get(f"/api/v1/organizations/{org}/audit-logs", headers=auth(owner),
                                    params={"action": "ai"})).json()
    assert audit["items"][0]["action"] == "ai.evaluation_run"


@pytest.mark.asyncio
async def test_eval_run_needs_admin_and_a_configured_model(async_client, use_client):
    owner, org = await register(async_client, "obs8-owner@example.com")
    use_client(None, obs_client_dep)
    r = await async_client.post("/api/v1/ai-observability/eval-runs", headers=auth(owner), params={"organization_id": org})
    assert r.status_code == 503
    analyst = await add_member(async_client, owner, org, "obs8-analyst@example.com", "analyst")
    use_client(ScriptedClient(), obs_client_dep)
    r = await async_client.post("/api/v1/ai-observability/eval-runs", headers=auth(analyst), params={"organization_id": org})
    assert r.status_code == 403
