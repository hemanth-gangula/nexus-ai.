"""The Profile page's per-column charts: what shape each column gets and
that the counts add up."""

import pandas as pd
import pytest

from app.profiling.distribution import column_distribution
from tests.org_helpers import auth, register


def _counts(d):
    return [(b["label"], b["count"]) for b in d["bins"]]


def test_whole_numbers_with_few_values_get_one_bar_each():
    d = column_distribution(pd.Series([0, 1, 1, 2, 2, 2, 6, None]), "integer")
    assert d["kind"] == "values"
    assert _counts(d) == [("0", 1), ("1", 2), ("2", 3), ("6", 1)]  # sorted by value, missing left out


def test_whole_numbers_over_a_range_get_round_bins_that_say_which_values_they_hold():
    d = column_distribution(pd.Series(range(0, 73)), "integer")
    assert d["kind"] == "histogram"
    assert [b["label"] for b in d["bins"]] == ["0–9", "10–19", "20–29", "30–39", "40–49", "50–59", "60–69", "70–79"]
    assert [b["count"] for b in d["bins"]] == [10, 10, 10, 10, 10, 10, 10, 3]
    assert (d["bins"][0]["start"], d["bins"][-1]["end"]) == (0, 80)

    # A maximum on an edge stays in the last bar, which then says so.
    d = column_distribution(pd.Series(range(0, 51)), "integer")
    assert d["bins"][-1]["label"] == "40–50" and d["bins"][-1]["count"] == 11
    assert sum(b["count"] for b in d["bins"]) == 51


def test_decimal_bins_say_where_an_edge_value_goes():
    values = pd.Series([0.5 + i * 0.25 for i in range(400)])  # 0.5 to 100.25
    d = column_distribution(values, "float")
    assert d["kind"] == "histogram" and len(d["bins"]) <= 21
    labels = [b["label"] for b in d["bins"]]
    assert labels[0] == "0 to under 5" and labels[-1] == "100 to 105"
    assert all("under" in label for label in labels[:-1])
    assert sum(b["count"] for b in d["bins"]) == 400
    # 5.0 sits on an edge: it is counted in "5 to under 10", not before it.
    assert d["bins"][0]["count"] == 18 and d["bins"][1]["count"] == 20


def test_a_single_value_and_no_values():
    assert _counts(column_distribution(pd.Series([7.5, 7.5]), "float")) == [("7.5", 2)]
    assert column_distribution(pd.Series([None, None], dtype=float), "integer")["kind"] == "empty"
    assert column_distribution(pd.Series([], dtype=object), "string")["kind"] == "empty"


@pytest.mark.parametrize(
    "dates, period, first, last, bars",
    [
        (["2026-01-01", "2026-01-03", "2026-01-03"], "day", "2026-01-01", "2026-01-03", 3),
        (["2021-01-15", "2021-03-02", "2024-10-30"], "month", "Jan 2021", "Oct 2024", 46),
        (["1990-06-01", "2026-01-01"], "year", "1990", "2026", 37),
        (["1925-06-01", "2026-01-01"], "decade", "1920s", "2020s", 11),
    ],
)
def test_dates_are_counted_per_period_with_gaps_kept(dates, period, first, last, bars):
    d = column_distribution(pd.Series(dates + [None]), "datetime")
    assert d["kind"] == "timeline" and d["period"] == period
    assert (d["bins"][0]["label"], d["bins"][-1]["label"], len(d["bins"])) == (first, last, bars)
    assert sum(b["count"] for b in d["bins"]) == len(dates)
    if period == "day":
        assert _counts(d) == [("2026-01-01", 1), ("2026-01-02", 0), ("2026-01-03", 2)]


def test_dates_with_time_zones_and_mixed_formats():
    d = column_distribution(pd.Series(["2026-03-01T10:00:00+05:30", "2026-03-02 08:00:00", "not a date"]), "datetime")
    assert d["kind"] == "timeline" and sum(b["count"] for b in d["bins"]) == 2


def test_text_shows_the_top_ten_and_what_the_rest_cover():
    values = pd.Series(["a"] * 30 + ["b"] * 20 + [f"v{i}" for i in range(12) for _ in range(2)] + [None] * 3)
    d = column_distribution(values, "string")
    assert d["kind"] == "top_values"
    assert _counts(d)[:2] == [("a", 30), ("b", 20)] and len(d["bins"]) == 10
    assert (d["other_values"], d["other_count"]) == (4, 8)  # 4 values of 2 rows left over
    assert sum(b["count"] for b in d["bins"]) + d["other_count"] == 74


def test_names_and_ids_get_no_bars():
    d = column_distribution(pd.Series([f"C{i:04d}" for i in range(400)]), "string")
    assert d == {"kind": "mostly_unique", "bins": [], "other_count": 0, "other_values": 400, "period": None}
    # Few rows: still worth showing.
    assert column_distribution(pd.Series(["x", "y", "z"]), "string")["kind"] == "top_values"


def test_true_false_and_long_labels():
    assert _counts(column_distribution(pd.Series([True, False, True]), "boolean")) == [("True", 2), ("False", 1)]
    d = column_distribution(pd.Series(["x" * 200]), "string")
    assert len(d["bins"][0]["label"]) == 60


async def test_the_profile_returns_a_distribution_and_outlier_limits_per_column(async_client, monkeypatch, tmp_path):
    monkeypatch.setattr("app.ingestion.file_storage.settings.upload_storage_path", str(tmp_path))
    token, org = await register(async_client, "profile-dist@example.com")
    csv = "region,units,signup\n" + "".join(
        f"{r},{u},2026-0{m}-01\n" for r, u, m in [("East", 1, 1), ("West", 2, 1), ("East", 2, 2), ("North", 40, 3)] * 3
    )
    upload = await async_client.post(
        "/api/v1/ingestion/upload", headers=auth(token), data={"organization_id": org},
        files={"file": ("d.csv", csv.encode(), "text/csv")},
    )
    dataset_id = upload.json()["dataset"]["id"]
    r = await async_client.get(f"/api/v1/profiling/datasets/{dataset_id}", headers=auth(token),
                               params={"organization_id": org})
    assert r.status_code == 200, r.text
    columns = {c["name"]: c for c in r.json()["columns"]}
    assert columns["region"]["distribution"]["kind"] == "top_values"
    assert _counts(columns["region"]["distribution"])[0] == ("East", 6)
    assert columns["units"]["distribution"]["kind"] == "values"
    assert columns["signup"]["distribution"]["period"] == "day"
    stats = columns["units"]["statistics"]
    assert stats["outlier_count"] == 3 and stats["outlier_high"] < 40 and stats["outlier_low"] < 1
