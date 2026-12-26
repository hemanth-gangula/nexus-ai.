"""Joining two datasets in Clean / Transform."""

import pandas as pd
import pytest

from app.etl.transformations import InvalidTransformationError, MAX_JOIN_ROWS, apply_steps, join_datasets
from tests.org_helpers import add_member, auth, register

SALES = pd.DataFrame({"region": ["West", None, "East", "North", "East"], "revenue": [200, 10, 100, 50, 150]})
TARGETS = pd.DataFrame({"Region": ["East", "West", "South"], "target": [300, 250, 90], "revenue": [1, 2, 3]})


def test_left_inner_and_outer_joins_keep_this_datasets_row_order():
    left, summary = join_datasets(SALES, TARGETS, "targets.csv", ["region"], ["Region"], "left")
    assert list(left.columns) == ["region", "revenue", "target", "revenue_targets"]
    assert list(left["region"]) == ["West", None, "East", "North", "East"]
    assert left["target"].tolist()[0] == 250 and pd.isna(left["target"].tolist()[1])
    assert summary == (
        "Joined with targets.csv on region = Region (keep every row of this dataset): 5 -> 5 rows; "
        "3 matched; 2 from this dataset had no match. Added: target, revenue_targets"
    )

    inner, summary = join_datasets(SALES, TARGETS, "targets.csv", ["region"], ["Region"], "inner")
    assert list(inner["region"]) == ["West", "East", "East"] and list(inner["target"]) == [250, 300, 300]
    assert "5 -> 3 rows; 3 matched. Added" in summary

    outer, summary = join_datasets(SALES, TARGETS, "targets.csv", ["region"], ["Region"], "outer")
    # The row only in targets comes last, with its region filled in.
    assert list(outer["region"]) == ["West", None, "East", "North", "East", "South"]
    assert outer["target"].tolist()[-1] == 90
    assert "1 only in targets.csv" in summary


def test_keys_match_across_number_and_text_and_missing_keys_never_match():
    ids = pd.DataFrame({"id": [1, 2, 3, None], "v": [1, 2, 3, 4]})
    names = pd.DataFrame({"id": ["1", "2.0", " 3 ", None], "name": ["a", "b", "c", "nobody"]})
    result, summary = join_datasets(ids, names, "names.xlsx", ["id"], ["id"], "left")
    assert result["name"].tolist()[:3] == ["a", "b", "c"] and pd.isna(result["name"].tolist()[3])
    assert "3 matched; 1 from this dataset had no match" in summary


def test_several_key_columns_and_repeated_keys():
    sales = pd.DataFrame({"region": ["East", "East"], "month": ["Jan", "Feb"], "revenue": [1, 2]})
    plan = pd.DataFrame({"region": ["East", "East", "East"], "month": ["Jan", "Feb", "Feb"], "target": [10, 20, 21]})
    result, summary = join_datasets(sales, plan, "plan.csv", ["region", "month"], ["region", "month"], "left")
    assert list(result.columns) == ["region", "month", "revenue", "target"]
    assert list(result["target"]) == [10, 20, 21]
    assert "plan.csv repeats 1 key value, so some rows appear more than once" in summary


def test_join_explosions_are_refused(monkeypatch):
    monkeypatch.setattr("app.etl.transformations.MAX_JOIN_ROWS", 50)
    many = pd.DataFrame({"k": ["x"] * 10})
    with pytest.raises(InvalidTransformationError, match="more than 50 rows"):
        join_datasets(many, many.assign(v=1), "many.csv", ["k"], ["k"])
    assert MAX_JOIN_ROWS == 1_000_000


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({"left_on": ["region"], "right_on": ["nope"]}, "Column 'nope' does not exist in targets.csv"),
        ({"left_on": ["nope"], "right_on": ["Region"]}, "Column 'nope' does not exist in this dataset"),
        ({"left_on": ["region"], "right_on": []}, "Choose which column of each dataset to match on"),
        ({"left_on": ["region"], "right_on": ["Region"], "how": "cross"}, "Unknown join 'cross'"),
    ],
)
def test_join_settings_are_checked(params, message):
    with pytest.raises(InvalidTransformationError, match=message):
        apply_steps(SALES, [{"type": "join", "params": {"dataset_id": "t", **params}}], {"t": ("targets.csv", TARGETS)})


def test_a_join_needs_the_other_dataset_loaded():
    with pytest.raises(InvalidTransformationError, match="Step 1: The dataset to join with wasn't found"):
        apply_steps(SALES, [{"type": "join", "params": {"dataset_id": "x", "left_on": ["region"], "right_on": ["Region"]}}])


async def _upload(client, token, org, name, body):
    r = await client.post(
        "/api/v1/ingestion/upload", headers=auth(token), data={"organization_id": org},
        files={"file": (name, body, "text/csv")},
    )
    assert r.status_code in (200, 201), r.text
    return r.json()["dataset"]["id"]


@pytest.mark.asyncio
async def test_join_preview_and_apply_through_the_api(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org = await register(async_client, "join1@example.com")
    sales = await _upload(async_client, token, org, "sales.csv", b"region,revenue\nEast,100\nWest,200\nNorth,50\n")
    targets = await _upload(async_client, token, org, "targets.csv", b"region,target\nEast,300\nWest,250\n")
    params = {"organization_id": org}
    steps = [
        {"type": "join", "params": {"dataset_id": targets, "left_on": ["region"], "right_on": ["region"], "how": "left"}},
        {"type": "filter_rows", "params": {"column": "target", "operator": "not_null"}},
    ]

    r = await async_client.post(f"/api/v1/etl/datasets/{sales}/preview", headers=auth(token), params=params, json={"steps": steps})
    assert r.status_code == 200, r.text
    preview = r.json()
    assert preview["columns"] == ["region", "revenue", "target"]
    assert preview["row_count_before"] == 3 and preview["row_count_after"] == 2
    assert preview["step_summaries"][0].startswith("Joined with targets.csv on region (keep every row of this dataset): 3 -> 3 rows")

    r = await async_client.post(
        f"/api/v1/etl/datasets/{sales}/apply", headers=auth(token), params=params,
        json={"steps": steps, "new_dataset_name": "sales with targets"},
    )
    assert r.status_code == 201, r.text
    new = r.json()["dataset"]
    assert new["name"] == "sales with targets" and new["row_count"] == 2
    assert [c["name"] for c in new["columns"]] == ["region", "revenue", "target"]
    rows = (await async_client.get(f"/api/v1/ingestion/datasets/{new['id']}/preview", headers=auth(token), params=params)).json()
    assert [(row["region"], row["target"]) for row in rows["rows"]] == [("East", 300), ("West", 250)]

    log = (await async_client.get(f"/api/v1/organizations/{org}/audit-logs", headers=auth(token))).json()["items"]
    applied = next(e for e in log if e["action"] == "dataset.transformation_applied")
    assert applied["details"]["joined_dataset_ids"] == [targets]

    # Viewers can preview a join, not apply it.
    viewer = await add_member(async_client, token, org, "join1-viewer@example.com", "viewer")
    assert (await async_client.post(f"/api/v1/etl/datasets/{sales}/preview", headers=auth(viewer), params=params, json={"steps": steps})).status_code == 200
    assert (await async_client.post(f"/api/v1/etl/datasets/{sales}/apply", headers=auth(viewer), params=params, json={"steps": steps})).status_code == 403


@pytest.mark.asyncio
async def test_a_dataset_from_another_organization_cannot_be_joined(async_client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org = await register(async_client, "join2@example.com")
    other_token, other_org = await register(async_client, "join2-other@example.com", "Other Corp")
    mine = await _upload(async_client, token, org, "sales.csv", b"region,revenue\nEast,100\n")
    theirs = await _upload(async_client, other_token, other_org, "secret.csv", b"region,salary\nEast,99999\n")
    for dataset_id in (theirs, "not-a-uuid"):
        steps = [{"type": "join", "params": {"dataset_id": dataset_id, "left_on": ["region"], "right_on": ["region"]}}]
        for action in ("preview", "apply"):
            r = await async_client.post(
                f"/api/v1/etl/datasets/{mine}/{action}", headers=auth(token), params={"organization_id": org}, json={"steps": steps}
            )
            assert r.status_code == 422 and r.json()["detail"] == "The dataset to join with wasn't found", r.text
