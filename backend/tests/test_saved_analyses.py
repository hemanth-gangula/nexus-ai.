"""Saved analyses: named KPIs and charts on the Analytics page."""

from types import SimpleNamespace

import pytest
from sqlalchemy import select

from app.models.audit_log import AuditLog
from app.models.saved_analysis import SavedAnalysis
from app.services.saved_analysis_service import columns_used, fit_problem
from tests.org_helpers import add_member, auth, register

SALES = b"region,product,revenue,order_date\nEast,A,100,2026-07-01\nWest,B,200,2026-07-02\nEast,B,150,2026-08-01\n"
# Next month's upload: the same columns, other rows.
SALES_AUGUST = b"region,product,revenue,order_date\nEast,A,300,2026-08-01\nNorth,C,50,2026-08-03\n"
# Revenue is text here and there is no product column.
OTHER = b"region,revenue,order_date\nEast,lots,2026-07-01\nWest,some,2026-07-02\n"

KPI = {"metric_column": "revenue", "groupby_column": "region", "date_column": None}
BAR = {"chart_type": "bar", "x": "region", "y": "revenue", "agg": "sum", "color": None}


@pytest.fixture(autouse=True)
def _uploads(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))


async def _upload(client, token, org, name="sales.csv", content=SALES) -> str:
    r = await client.post(
        "/api/v1/ingestion/upload", headers=auth(token), data={"organization_id": org},
        files={"file": (name, content, "text/csv")},
    )
    assert r.status_code == 201, r.text
    return r.json()["dataset"]["id"]


async def _save(client, token, org, ds, name, kind="kpi", settings=None, note=""):
    return await client.post(
        f"/api/v1/analytics/datasets/{ds}/saved", headers=auth(token), params={"organization_id": org},
        json={"name": name, "kind": kind, "settings": settings if settings is not None else KPI, "note": note},
    )


async def _list(client, token, org, ds):
    r = await client.get(f"/api/v1/analytics/datasets/{ds}/saved", headers=auth(token), params={"organization_id": org})
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.asyncio
async def test_save_and_list(async_client, db_session):
    token, org = await register(async_client, "saved1@example.com")
    ds = await _upload(async_client, token, org)

    kpi = await _save(async_client, token, org, ds, "  Revenue by region ", note="For the Monday meeting")
    assert kpi.status_code == 201, kpi.text
    body = kpi.json()
    assert body["name"] == "Revenue by region" and body["note"] == "For the Monday meeting"
    # Unset fields aren't kept.
    assert body["settings"] == {"metric_column": "revenue", "groupby_column": "region"}
    assert body["dataset_name"] == "sales.csv" and body["created_by_name"] == "saved1" and body["can_edit"] is True

    chart = await _save(async_client, token, org, ds, "Revenue bar", "chart", BAR)
    assert chart.status_code == 201, chart.text
    assert chart.json()["settings"] == {"chart_type": "bar", "x": "region", "y": "revenue", "agg": "sum"}

    listed = await _list(async_client, token, org, ds)
    assert {a["name"] for a in listed["saved"]} == {"Revenue by region", "Revenue bar"}
    assert listed["from_other_datasets"] == []

    audit = (await db_session.execute(select(AuditLog).where(AuditLog.action == "analysis.saved"))).scalars().all()
    assert sorted(a.details["name"] for a in audit) == ["Revenue bar", "Revenue by region"]


@pytest.mark.asyncio
async def test_only_working_analyses_are_saved(async_client, db_session):
    token, org = await register(async_client, "saved2@example.com")
    ds = await _upload(async_client, token, org)

    missing = await _save(async_client, token, org, ds, "Bad", "chart", {"chart_type": "bar", "x": "country", "y": "revenue", "agg": "sum"})
    assert missing.status_code == 422 and "country" in missing.json()["detail"]
    text_metric = await _save(async_client, token, org, ds, "Bad", "kpi", {"metric_column": "region"})
    assert text_metric.status_code == 422 and "region" in text_metric.json()["detail"]
    unknown_type = await _save(async_client, token, org, ds, "Bad", "chart", {"chart_type": "radar", "x": "region"})
    assert unknown_type.status_code == 422 and "radar" in unknown_type.json()["detail"]
    malformed = await _save(async_client, token, org, ds, "Bad", "kpi", {"groupby_column": "region"})
    assert malformed.status_code == 422 and "metric_column" in malformed.json()["detail"]
    bad_kind = await _save(async_client, token, org, ds, "Bad", "table")
    assert bad_kind.status_code == 422
    blank = await _save(async_client, token, org, ds, "   ")
    assert blank.status_code == 422
    assert (await db_session.execute(select(SavedAnalysis))).scalars().all() == []

    assert (await _save(async_client, token, org, ds, "Revenue")).status_code == 201
    taken = await _save(async_client, token, org, ds, "REVENUE ")
    assert taken.status_code == 409 and "already has an analysis called" in taken.json()["detail"]
    # The same name on another dataset is fine.
    other = await _upload(async_client, token, org, "sales-copy.csv", SALES_AUGUST)
    assert (await _save(async_client, token, org, other, "Revenue")).status_code == 201


@pytest.mark.asyncio
async def test_reuse_on_a_dataset_with_the_same_columns(async_client):
    token, org = await register(async_client, "saved3@example.com")
    july = await _upload(async_client, token, org, "july.csv")
    august = await _upload(async_client, token, org, "august.csv", SALES_AUGUST)
    other = await _upload(async_client, token, org, "other.csv", OTHER)

    assert (await _save(async_client, token, org, july, "Revenue by region")).status_code == 201
    assert (await _save(async_client, token, org, july, "Rows per product", "chart", {"chart_type": "pie", "x": "product", "agg": "count"})).status_code == 201
    assert (await _save(async_client, token, org, july, "Rows per region", "chart", {"chart_type": "bar", "x": "region", "agg": "count"})).status_code == 201

    on_august = await _list(async_client, token, org, august)
    assert on_august["saved"] == []
    assert {a["name"] for a in on_august["from_other_datasets"]} == {"Revenue by region", "Rows per product", "Rows per region"}
    assert {a["dataset_name"] for a in on_august["from_other_datasets"]} == {"july.csv"}

    # other.csv has no product column and its revenue is text: only the row count by region fits.
    on_other = await _list(async_client, token, org, other)
    assert [a["name"] for a in on_other["from_other_datasets"]] == ["Rows per region"]


@pytest.mark.asyncio
async def test_who_may_save_rename_and_delete(async_client, db_session):
    owner, org = await register(async_client, "saved4@example.com")
    params = {"organization_id": org}
    analyst = await add_member(async_client, owner, org, "saved4-analyst@example.com", "analyst")
    other_analyst = await add_member(async_client, owner, org, "saved4-other@example.com", "analyst")
    viewer = await add_member(async_client, owner, org, "saved4-viewer@example.com", "viewer")
    admin = await add_member(async_client, owner, org, "saved4-admin@example.com", "admin")
    ds = await _upload(async_client, analyst, org)

    assert (await _save(async_client, viewer, org, ds, "Mine")).status_code == 403
    saved = await _save(async_client, analyst, org, ds, "Revenue by region")
    analysis_id = saved.json()["id"]
    second = (await _save(async_client, analyst, org, ds, "Revenue bar", "chart", BAR)).json()["id"]

    # Everyone can see it; only the analyst who saved it and admins may change it.
    assert [a["can_edit"] for a in (await _list(async_client, viewer, org, ds))["saved"]] == [False, False]
    assert all(a["can_edit"] is False for a in (await _list(async_client, other_analyst, org, ds))["saved"])
    assert all(a["can_edit"] is True for a in (await _list(async_client, admin, org, ds))["saved"])

    url = f"/api/v1/analytics/saved/{analysis_id}"
    assert (await async_client.patch(url, headers=auth(other_analyst), params=params, json={"name": "X"})).status_code == 403
    assert (await async_client.patch(url, headers=auth(viewer), params=params, json={"name": "X"})).status_code == 403
    taken = await async_client.patch(url, headers=auth(analyst), params=params, json={"name": "revenue bar"})
    assert taken.status_code == 409
    renamed = await async_client.patch(url, headers=auth(analyst), params=params, json={"name": "Regional revenue", "note": "Q3"})
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "Regional revenue" and renamed.json()["note"] == "Q3"
    assert renamed.json()["created_by_name"] == "Invitee"  # invited members are all named so
    # Keeping its own name (in other letters) isn't a clash.
    assert (await async_client.patch(url, headers=auth(admin), params=params, json={"name": "REGIONAL REVENUE"})).status_code == 200

    assert (await async_client.delete(url, headers=auth(other_analyst), params=params)).status_code == 403
    assert (await async_client.delete(url, headers=auth(analyst), params=params)).status_code == 204
    assert (await async_client.delete(url, headers=auth(analyst), params=params)).status_code == 404
    assert (await async_client.delete(f"/api/v1/analytics/saved/{second}", headers=auth(admin), params=params)).status_code == 204
    assert (await _list(async_client, owner, org, ds))["saved"] == []

    actions = (await db_session.execute(select(AuditLog.action).where(AuditLog.resource_type == "saved_analysis"))).scalars().all()
    assert sorted(actions) == ["analysis.deleted", "analysis.deleted", "analysis.renamed", "analysis.renamed",
                               "analysis.saved", "analysis.saved"]


@pytest.mark.asyncio
async def test_other_organizations_cannot_see_or_change_them(async_client):
    token, org = await register(async_client, "saved5@example.com")
    ds = await _upload(async_client, token, org)
    analysis_id = (await _save(async_client, token, org, ds, "Revenue")).json()["id"]
    outsider, other_org = await register(async_client, "saved5-out@example.com", "Other Inc")
    their_ds = await _upload(async_client, outsider, other_org)

    # Same columns, but another organization: not offered.
    assert (await _list(async_client, outsider, other_org, their_ds))["from_other_datasets"] == []
    r = await async_client.get(f"/api/v1/analytics/datasets/{ds}/saved", headers=auth(outsider), params={"organization_id": other_org})
    assert r.status_code == 404
    r = await async_client.delete(f"/api/v1/analytics/saved/{analysis_id}", headers=auth(outsider), params={"organization_id": other_org})
    assert r.status_code == 404
    r = await async_client.get(f"/api/v1/analytics/datasets/{ds}/saved", headers=auth(outsider), params={"organization_id": org})
    assert r.status_code == 403


def _dataset(**types):
    return SimpleNamespace(columns=[SimpleNamespace(name=n, inferred_type=t) for n, t in types.items()])


def test_which_columns_an_analysis_reads():
    assert columns_used("kpi", {"metric_column": "revenue", "date_column": "day"}) == [("revenue", True), ("day", False)]
    assert columns_used("chart", {"chart_type": "bar", "x": "region", "y": "revenue", "agg": "mean", "color": "product"}) == [
        ("region", False), ("revenue", True), ("product", False)
    ]
    assert columns_used("chart", {"chart_type": "pie", "x": "region", "agg": "count"}) == [("region", False)]
    assert columns_used("chart", {"chart_type": "scatter", "x": "price", "y": "units"}) == [("price", True), ("units", True)]
    assert columns_used("chart", {"chart_type": "heatmap", "x": "region", "y": "product"}) == [("region", False), ("product", False)]


def test_whether_an_analysis_fits_a_dataset():
    sales = _dataset(region="string", revenue="float", units="integer", day="datetime")
    assert fit_problem("kpi", {"metric_column": "revenue", "groupby_column": "region"}, sales) is None
    assert fit_problem("kpi", {"metric_column": "profit"}, sales) == "it has no 'profit' column"
    assert fit_problem("kpi", {"metric_column": "region"}, sales) == "'region' isn't a number column"
    assert fit_problem("chart", {"chart_type": "histogram", "x": "region"}, sales) is None
    assert fit_problem("chart", {"chart_type": "correlation_heatmap"}, sales) is None
    assert fit_problem("chart", {"chart_type": "correlation_heatmap"}, _dataset(revenue="float", region="string")) == (
        "it needs two number columns"
    )
