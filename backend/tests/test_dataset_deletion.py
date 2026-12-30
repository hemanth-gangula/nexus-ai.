"""Deleting a dataset: who may, what goes with it, what stays, and its files."""

import uuid
from pathlib import Path

import pytest
from sqlalchemy import func, select

from app.models.agent_chat import AgentConversation, AgentTurn
from app.models.ai_observability import AIInteraction
from app.models.alert import AlertEvent, AlertRule
from app.models.audit_log import AuditLog
from app.models.chat import ChatConversation, ChatMessage
from app.models.dataset import Dataset, DatasetColumn, ImportRecord, TransformationHistory
from app.models.ml_model import MLModel
from app.models.report import Report
from app.models.report_schedule import ReportSchedule
from app.models.saved_analysis import SavedAnalysis
from tests.org_helpers import add_member, auth, register, user_id_of
from tests.test_report_schedules import CSV, _body


async def _upload(client, token, org, name="sales.csv"):
    r = await client.post(
        "/api/v1/ingestion/upload", headers=auth(token), data={"organization_id": org},
        files={"file": (name, CSV, "text/csv")},
    )
    assert r.status_code == 201, r.text
    return r.json()["dataset"]


async def _count(session, model, *where):
    return (await session.execute(select(func.count()).select_from(model).where(*where))).scalar_one()


async def _attach_everything(client, session, token, org, ds):
    """A report, a schedule, an alert rule that fired, a data chat, a saved ML model,
    an agent chat turn and a logged AI question, all about this dataset."""
    params = {"organization_id": org}
    report = await client.post(
        f"/api/v1/reports/datasets/{ds}/generate", headers=auth(token), params=params,
        json={"format": "csv", "metric_column": "revenue", "groupby_column": "region"},
    )
    assert report.status_code == 201, report.text
    assert (await client.post("/api/v1/report-schedules", headers=auth(token), params=params, json=_body(ds))).status_code == 201
    rule = await client.post(
        f"/api/v1/alerts/datasets/{ds}/rules", headers=auth(token), params=params,
        json={"name": "Revenue", "metric_type": "threshold", "metric_column": "revenue", "aggregation": "sum",
              "condition": "gt", "threshold_value": 1, "severity": "warning"},
    )
    assert rule.status_code == 201, rule.text
    evaluated = await client.post(f"/api/v1/alerts/rules/{rule.json()['id']}/evaluate", headers=auth(token), params=params)
    assert evaluated.status_code == 200 and evaluated.json()["triggered"] is True

    user_id = uuid.UUID(await user_id_of(client, token))
    org_id, ds_id = uuid.UUID(org), uuid.UUID(ds)
    chat = ChatConversation(organization_id=org_id, dataset_id=ds_id, user_id=user_id, title="Sales chat")
    chat.messages.append(ChatMessage(position=0, role="user", kind="text", content="Hi"))
    agent_chat = AgentConversation(organization_id=org_id, user_id=user_id, title="Agents")
    session.add_all([
        chat,
        agent_chat,
        MLModel(organization_id=org_id, dataset_id=ds_id, created_by_user_id=user_id, kind="forecast", name="Plan",
                target="revenue", version=1, method="linear", parameters={}, metrics={}, result={}, dataset_rows=4),
        SavedAnalysis(organization_id=org_id, dataset_id=ds_id, created_by_user_id=user_id, name="Revenue by region",
                      kind="kpi", settings={"metric_column": "revenue", "groupby_column": "region"}),
        AIInteraction(organization_id=org_id, user_id=user_id, kind="nl_sql", dataset_id=ds_id,
                      question="Total revenue?", outcome="answered"),
    ])
    await session.flush()
    session.add(AgentTurn(conversation_id=agent_chat.id, position=0, question="Summarise", dataset_id=ds_id, response={}))
    await session.commit()
    return report.json()["id"]


@pytest.mark.asyncio
async def test_delete_removes_the_dataset_and_what_depends_on_it(async_client, db_session, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org = await register(async_client, "delete1@example.com")
    params = {"organization_id": org}
    dataset = await _upload(async_client, token, org)
    ds = dataset["id"]
    keep = await _upload(async_client, token, org, "other.csv")
    await _attach_everything(async_client, db_session, token, org, ds)
    report_path = (await db_session.execute(select(Report.storage_path))).scalar_one()
    dataset_folder = Path((await db_session.get(Dataset, uuid.UUID(ds))).storage_path).parent
    assert dataset_folder.exists() and Path(report_path).exists()

    impact = await async_client.get(f"/api/v1/ingestion/datasets/{ds}/deletion-impact", headers=auth(token), params=params)
    assert impact.status_code == 200, impact.text
    assert impact.json() == {
        "reports": 1, "report_schedules": 1, "alert_rules": 1, "chats": 1, "ml_models": 1,
        "saved_analyses": 1, "transformations": 0, "derived_datasets": [], "can_delete": True,
    }

    r = await async_client.delete(f"/api/v1/ingestion/datasets/{ds}", headers=auth(token), params=params)
    assert r.status_code == 204, r.text

    ds_id = uuid.UUID(ds)
    assert await db_session.get(Dataset, ds_id) is None
    for model, where in [
        (DatasetColumn, DatasetColumn.dataset_id == ds_id), (Report, Report.dataset_id == ds_id),
        (ReportSchedule, ReportSchedule.dataset_id == ds_id), (AlertRule, AlertRule.dataset_id == ds_id),
        (AlertEvent, True), (ChatConversation, True), (ChatMessage, True), (MLModel, True),
        (SavedAnalysis, True),
    ]:
        assert await _count(db_session, model, where) == 0, model.__name__
    # History stays, no longer linked to the dataset.
    assert await _count(db_session, ImportRecord, ImportRecord.filename == "sales.csv", ImportRecord.dataset_id.is_(None)) == 1
    assert await _count(db_session, AIInteraction, AIInteraction.dataset_id.is_(None)) == 1
    assert await _count(db_session, AgentTurn, AgentTurn.dataset_id.is_(None)) == 1
    # Its files are gone; the other dataset's aren't.
    assert not dataset_folder.exists() and not Path(report_path).exists()
    other = await db_session.get(Dataset, uuid.UUID(keep["id"]))
    assert Path(other.storage_path).exists()

    listed = (await async_client.get("/api/v1/ingestion/datasets", headers=auth(token), params=params)).json()
    assert [d["id"] for d in listed] == [keep["id"]]
    assert (await async_client.get(f"/api/v1/ingestion/datasets/{ds}", headers=auth(token), params=params)).status_code == 404
    assert (await async_client.delete(f"/api/v1/ingestion/datasets/{ds}", headers=auth(token), params=params)).status_code == 404

    audit = (await db_session.execute(select(AuditLog).where(AuditLog.action == "dataset.deleted"))).scalar_one()
    assert audit.resource_id == ds and audit.details["name"] == "sales.csv" and audit.details["reports"] == 1


@pytest.mark.asyncio
async def test_who_may_delete(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    owner, org = await register(async_client, "delete2@example.com")
    params = {"organization_id": org}
    analyst = await add_member(async_client, owner, org, "delete2-analyst@example.com", "analyst")
    other_analyst = await add_member(async_client, owner, org, "delete2-other@example.com", "analyst")
    viewer = await add_member(async_client, owner, org, "delete2-viewer@example.com", "viewer")
    admin = await add_member(async_client, owner, org, "delete2-admin@example.com", "admin")

    mine = (await _upload(async_client, analyst, org, "mine.csv"))["id"]
    theirs = (await _upload(async_client, analyst, org, "theirs.csv"))["id"]

    async def can(token, ds):
        return (await async_client.get(f"/api/v1/ingestion/datasets/{ds}/deletion-impact", headers=auth(token), params=params)).json()["can_delete"]

    assert await can(analyst, mine) is True
    assert await can(other_analyst, mine) is False and await can(viewer, mine) is False and await can(admin, mine) is True

    r = await async_client.delete(f"/api/v1/ingestion/datasets/{mine}", headers=auth(viewer), params=params)
    assert r.status_code == 403
    r = await async_client.delete(f"/api/v1/ingestion/datasets/{mine}", headers=auth(other_analyst), params=params)
    assert r.status_code == 403 and "the person who uploaded" in r.json()["detail"]
    assert (await async_client.delete(f"/api/v1/ingestion/datasets/{mine}", headers=auth(analyst), params=params)).status_code == 204
    assert (await async_client.delete(f"/api/v1/ingestion/datasets/{theirs}", headers=auth(admin), params=params)).status_code == 204

    # Another organization can't see or delete this one's datasets.
    kept = (await _upload(async_client, owner, org, "kept.csv"))["id"]
    stranger, other_org = await register(async_client, "delete3@example.com", "Other Corp")
    r = await async_client.delete(f"/api/v1/ingestion/datasets/{kept}", headers=auth(stranger), params={"organization_id": other_org})
    assert r.status_code == 404
    r = await async_client.delete(f"/api/v1/ingestion/datasets/{kept}", headers=auth(stranger), params=params)
    assert r.status_code == 403


@pytest.mark.asyncio
async def test_a_dataset_with_transform_results_is_deleted_after_them(async_client, db_session, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org = await register(async_client, "delete4@example.com")
    params = {"organization_id": org}
    ds = (await _upload(async_client, token, org))["id"]
    applied = await async_client.post(
        f"/api/v1/etl/datasets/{ds}/apply", headers=auth(token), params=params,
        json={"steps": [{"type": "filter_rows", "params": {"column": "revenue", "operator": "gt", "value": "0"}}],
              "new_dataset_name": "Cleaned sales"},
    )
    assert applied.status_code in (200, 201), applied.text
    derived = applied.json()["dataset"]["id"]

    impact = (await async_client.get(f"/api/v1/ingestion/datasets/{ds}/deletion-impact", headers=auth(token), params=params)).json()
    assert impact["derived_datasets"] == [{"id": derived, "name": "Cleaned sales"}] and impact["transformations"] == 1
    r = await async_client.delete(f"/api/v1/ingestion/datasets/{ds}", headers=auth(token), params=params)
    assert r.status_code == 409 and "Cleaned sales" in r.json()["detail"] and "Delete them first" in r.json()["detail"]
    assert await db_session.get(Dataset, uuid.UUID(ds)) is not None

    # The result goes first (taking its transformation record), then the source can go.
    assert (await async_client.delete(f"/api/v1/ingestion/datasets/{derived}", headers=auth(token), params=params)).status_code == 204
    assert await _count(db_session, TransformationHistory, True) == 0
    assert (await async_client.delete(f"/api/v1/ingestion/datasets/{ds}", headers=auth(token), params=params)).status_code == 204
