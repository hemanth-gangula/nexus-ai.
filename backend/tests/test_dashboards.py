"""Dashboards: pages of saved analyses from one or more datasets."""

import pytest
from sqlalchemy import func, select

from app.models.audit_log import AuditLog
from app.models.dashboard import Dashboard, DashboardTile
from tests.org_helpers import add_member, auth, register

SALES = b"region,product,revenue,order_date\nEast,A,100,2026-07-01\nWest,B,200,2026-07-02\nEast,B,150,2026-08-01\n"
COSTS = b"team,cost\nOps,40\nSales,60\n"


@pytest.fixture(autouse=True)
def _uploads(tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))


async def _upload(client, token, org, name, content) -> str:
    r = await client.post(
        "/api/v1/ingestion/upload", headers=auth(token), data={"organization_id": org},
        files={"file": (name, content, "text/csv")},
    )
    assert r.status_code == 201, r.text
    return r.json()["dataset"]["id"]


async def _save(client, token, org, ds, name, kind, settings) -> str:
    r = await client.post(
        f"/api/v1/analytics/datasets/{ds}/saved", headers=auth(token), params={"organization_id": org},
        json={"name": name, "kind": kind, "settings": settings},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def _setup(client, token, org):
    """Two datasets, three saved analyses."""
    sales = await _upload(client, token, org, "sales.csv", SALES)
    costs = await _upload(client, token, org, "costs.csv", COSTS)
    kpi = await _save(client, token, org, sales, "Revenue by region", "kpi", {"metric_column": "revenue", "groupby_column": "region"})
    pie = await _save(client, token, org, sales, "Revenue share", "chart", {"chart_type": "pie", "x": "region", "y": "revenue", "agg": "sum"})
    cost = await _save(client, token, org, costs, "Cost by team", "chart", {"chart_type": "bar", "x": "team", "y": "cost", "agg": "sum"})
    return sales, costs, kpi, pie, cost


def _api(client, token, org):
    params = {"organization_id": org}

    async def call(method, path, **kw):
        return await client.request(method, f"/api/v1/dashboards{path}", headers=auth(token), params=params, **kw)

    return call


@pytest.mark.asyncio
async def test_build_a_dashboard_from_several_datasets(async_client, db_session):
    token, org = await register(async_client, "dash1@example.com")
    _, _, kpi, pie, cost = await _setup(async_client, token, org)
    api = _api(async_client, token, org)

    created = await api("POST", "", json={"name": " Weekly review ", "description": "Monday numbers"})
    assert created.status_code == 201, created.text
    dash = created.json()
    assert dash["name"] == "Weekly review" and dash["tiles"] == [] and dash["can_edit"] is True
    url = f"/{dash['id']}"

    r = await api("POST", f"{url}/tiles", json={"saved_analysis_id": kpi, "width": "full"})
    assert r.status_code == 201, r.text
    await api("POST", f"{url}/tiles", json={"saved_analysis_id": pie})
    r = await api("POST", f"{url}/tiles", json={"saved_analysis_id": cost})
    tiles = r.json()["tiles"]
    assert [t["analysis"]["name"] for t in tiles] == ["Revenue by region", "Revenue share", "Cost by team"]
    assert [t["width"] for t in tiles] == ["full", "half", "half"]
    assert [t["position"] for t in tiles] == [0, 1, 2]
    # Each tile carries what's needed to run it: its dataset and settings.
    assert tiles[2]["analysis"]["dataset_name"] == "costs.csv"
    assert tiles[2]["analysis"]["settings"] == {"chart_type": "bar", "x": "team", "y": "cost", "agg": "sum"}
    assert tiles[0]["analysis"]["dashboards"] == 1

    # The same analysis twice is refused.
    twice = await api("POST", f"{url}/tiles", json={"saved_analysis_id": pie})
    assert twice.status_code == 422 and "already on this dashboard" in twice.json()["detail"]

    # Reorder, resize, remove.
    ids = [t["id"] for t in tiles]
    r = await api("PUT", f"{url}/tiles/order", json={"tile_ids": [ids[2], ids[0], ids[1]]})
    assert [t["analysis"]["name"] for t in r.json()["tiles"]] == ["Cost by team", "Revenue by region", "Revenue share"]
    bad = await api("PUT", f"{url}/tiles/order", json={"tile_ids": [ids[0], ids[1]]})
    assert bad.status_code == 422
    r = await api("PATCH", f"{url}/tiles/{ids[1]}", json={"width": "full"})
    # Order is now cost, KPI (full), pie: widening the pie makes the last one full too.
    assert [t["width"] for t in r.json()["tiles"]] == ["half", "full", "full"]
    assert (await api("PATCH", f"{url}/tiles/{ids[1]}", json={"width": "huge"})).status_code == 422
    r = await api("DELETE", f"{url}/tiles/{ids[0]}")
    assert r.status_code == 200
    # Removing the KPI closes the gap.
    assert [(t["analysis"]["name"], t["position"]) for t in r.json()["tiles"]] == [
        ("Cost by team", 0), ("Revenue share", 1)
    ]

    listed = (await api("GET", "")).json()
    assert [(d["name"], d["tile_count"], d["created_by_name"]) for d in listed] == [("Weekly review", 2, "dash1")]

    # The org-wide list of saved analyses, for the tile picker.
    picker = await async_client.get("/api/v1/analytics/saved", headers=auth(token), params={"organization_id": org})
    assert [(a["dataset_name"], a["name"], a["dashboards"]) for a in picker.json()] == [
        ("costs.csv", "Cost by team", 1), ("sales.csv", "Revenue by region", 0), ("sales.csv", "Revenue share", 1)
    ]

    renamed = await api("PATCH", url, json={"name": "Monday review"})
    assert renamed.json()["name"] == "Monday review" and renamed.json()["description"] == "Monday numbers"
    assert (await api("DELETE", url)).status_code == 204
    assert (await api("GET", url)).status_code == 404
    assert (await db_session.execute(select(func.count()).select_from(DashboardTile))).scalar_one() == 0

    actions = (await db_session.execute(select(AuditLog.action).where(AuditLog.resource_type == "dashboard"))).scalars().all()
    assert sorted(actions) == ["dashboard.created", "dashboard.deleted", "dashboard.updated"]


@pytest.mark.asyncio
async def test_names_and_limits(async_client):
    token, org = await register(async_client, "dash2@example.com")
    api = _api(async_client, token, org)
    first = (await api("POST", "", json={"name": "Sales"})).json()
    assert (await api("POST", "", json={"name": "SALES "})).status_code == 409
    assert (await api("POST", "", json={"name": "   "})).status_code == 422
    other = (await api("POST", "", json={"name": "Costs"})).json()
    assert (await api("PATCH", f"/{other['id']}", json={"name": "sales"})).status_code == 409
    # A saved analysis from another organization, or one that doesn't exist, can't be added.
    outsider, other_org = await register(async_client, "dash2-out@example.com", "Other Inc")
    ds = await _upload(async_client, outsider, other_org, "theirs.csv", SALES)
    theirs = await _save(async_client, outsider, other_org, ds, "Theirs", "kpi", {"metric_column": "revenue"})
    r = await api("POST", f"/{first['id']}/tiles", json={"saved_analysis_id": theirs})
    assert r.status_code == 422 and "wasn't found" in r.json()["detail"]


@pytest.mark.asyncio
async def test_who_may_view_and_change(async_client):
    owner, org = await register(async_client, "dash3@example.com")
    analyst = await add_member(async_client, owner, org, "dash3-analyst@example.com", "analyst")
    other_analyst = await add_member(async_client, owner, org, "dash3-other@example.com", "analyst")
    viewer = await add_member(async_client, owner, org, "dash3-viewer@example.com", "viewer")
    admin = await add_member(async_client, owner, org, "dash3-admin@example.com", "admin")
    _, _, kpi, pie, _ = await _setup(async_client, analyst, org)

    assert (await _api(async_client, viewer, org)("POST", "", json={"name": "Mine"})).status_code == 403
    dash = (await _api(async_client, analyst, org)("POST", "", json={"name": "Team view"})).json()
    url = f"/{dash['id']}"
    await _api(async_client, analyst, org)("POST", f"{url}/tiles", json={"saved_analysis_id": kpi})

    # Everyone sees it; only its maker and admins change it.
    seen = await _api(async_client, viewer, org)("GET", url)
    assert seen.status_code == 200 and seen.json()["can_edit"] is False and len(seen.json()["tiles"]) == 1
    assert (await _api(async_client, other_analyst, org)("GET", "")).json()[0]["can_edit"] is False
    for token in (viewer, other_analyst):
        api = _api(async_client, token, org)
        assert (await api("POST", f"{url}/tiles", json={"saved_analysis_id": pie})).status_code == 403
        assert (await api("PATCH", url, json={"name": "X"})).status_code == 403
        assert (await api("DELETE", url)).status_code == 403
    r = await _api(async_client, admin, org)("POST", f"{url}/tiles", json={"saved_analysis_id": pie})
    assert r.status_code == 201 and len(r.json()["tiles"]) == 2

    # Another organization can't see it.
    outsider, other_org = await register(async_client, "dash3-out@example.com", "Other Inc")
    assert (await _api(async_client, outsider, other_org)("GET", url)).status_code == 404
    assert (await _api(async_client, outsider, other_org)("GET", "")).json() == []


@pytest.mark.asyncio
async def test_tiles_go_when_their_analysis_or_dataset_does(async_client, db_session):
    token, org = await register(async_client, "dash4@example.com")
    sales, costs, kpi, pie, cost = await _setup(async_client, token, org)
    api = _api(async_client, token, org)
    dash = (await api("POST", "", json={"name": "All"})).json()
    for analysis in (kpi, pie, cost):
        await api("POST", f"/{dash['id']}/tiles", json={"saved_analysis_id": analysis})

    # Deleting a saved analysis takes its tile off; the rest stay.
    params = {"organization_id": org}
    assert (await async_client.delete(f"/api/v1/analytics/saved/{pie}", headers=auth(token), params=params)).status_code == 204
    assert [t["analysis"]["name"] for t in (await api("GET", f"/{dash['id']}")).json()["tiles"]] == ["Revenue by region", "Cost by team"]

    # Deleting a dataset takes its analyses' tiles off.
    assert (await async_client.delete(f"/api/v1/ingestion/datasets/{costs}", headers=auth(token), params=params)).status_code == 204
    assert [t["analysis"]["name"] for t in (await api("GET", f"/{dash['id']}")).json()["tiles"]] == ["Revenue by region"]
    assert (await db_session.execute(select(func.count()).select_from(DashboardTile))).scalar_one() == 1
    assert (await db_session.execute(select(func.count()).select_from(Dashboard))).scalar_one() == 1
