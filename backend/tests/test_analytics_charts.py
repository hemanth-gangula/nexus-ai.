import pandas as pd
import pytest

from app.analytics.charts import InvalidChartRequestError, UnsupportedChartTypeError, build_chart


@pytest.fixture()
def df():
    return pd.DataFrame(
        {
            "region": ["East", "West", "East", "West"],
            "revenue": [100, 200, 150, 250],
            "units": [1, 2, 3, 4],
        }
    )


def test_build_bar_chart_uses_real_values(df):
    fig = build_chart(df, "bar", x="region", y="revenue")
    assert fig["data"][0]["type"] == "bar"
    all_y_values = [v for trace in fig["data"] for v in trace["y"]]
    assert sorted(all_y_values) == [100, 150, 200, 250]


def test_build_pie_chart(df):
    fig = build_chart(df, "pie", x="region", y="revenue")
    assert fig["data"][0]["type"] == "pie"


def test_build_scatter_chart(df):
    fig = build_chart(df, "scatter", x="units", y="revenue")
    assert fig["data"][0]["type"] == "scatter"


def test_build_correlation_heatmap(df):
    fig = build_chart(df, "correlation_heatmap")
    assert fig["data"][0]["type"] == "heatmap"


def test_unsupported_chart_type_raises():
    with pytest.raises(UnsupportedChartTypeError):
        build_chart(pd.DataFrame({"a": [1]}), "not_a_real_chart_type")


def test_bar_chart_requires_x_and_y(df):
    with pytest.raises(InvalidChartRequestError):
        build_chart(df, "bar", x="region")


def test_chart_rejects_nonexistent_column(df):
    with pytest.raises(InvalidChartRequestError):
        build_chart(df, "bar", x="region", y="does_not_exist")


def test_warm_up_builds_every_chart_type(monkeypatch):
    import app.analytics.charts as charts

    built: list[str] = []
    real = charts.build_chart
    monkeypatch.setattr(charts, "build_chart", lambda df, t, **kw: built.append(t) or real(df, t, **kw))
    charts.warm_up_charts()
    assert sorted(built) == sorted(charts.SUPPORTED_CHART_TYPES)


@pytest.mark.parametrize(("agg", "east", "west"), [("sum", 250, 450), ("mean", 125, 225), ("min", 100, 200), ("max", 150, 250)])
def test_bar_can_show_one_summary_per_group(df, agg, east, west):
    fig = build_chart(df, "bar", x="region", y="revenue", agg=agg)
    trace = fig["data"][0]
    assert dict(zip(trace["x"], trace["y"])) == {"East": east, "West": west}
    assert fig["layout"]["yaxis"]["title"]["text"].endswith("revenue")


def test_count_needs_no_value_column_and_pie_and_line_summarise_too(df):
    count = build_chart(df, "bar", x="region", agg="count")["data"][0]
    assert dict(zip(count["x"], count["y"])) == {"East": 2, "West": 2}
    pie = build_chart(df, "pie", x="region", y="revenue", agg="sum")["data"][0]
    assert dict(zip(pie["labels"], pie["values"])) == {"East": 250, "West": 450}
    line = build_chart(df, "line", x="region", y="units", agg="sum")["data"][0]
    assert list(line["y"]) == [4, 6]


def test_summary_split_by_color(df):
    df = df.assign(channel=["web", "web", "shop", "web"])
    fig = build_chart(df, "bar", x="region", y="revenue", color="channel", agg="sum")
    totals = {(t["name"], x): y for t in fig["data"] for x, y in zip(t["x"], t["y"])}
    assert totals == {("web", "East"): 100, ("shop", "East"): 150, ("web", "West"): 450}


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"chart_type": "bar", "x": "region", "agg": "median"}, "Unknown summary 'median'"),
        ({"chart_type": "bar", "x": "region", "agg": "sum"}, "Choose the column to total"),
        ({"chart_type": "bar", "x": "region", "y": "region", "agg": "sum"}, "different column for the values"),
        ({"chart_type": "bar", "x": "units", "y": "region", "agg": "mean"}, "'region' has no numbers to average"),
        ({"chart_type": "heatmap", "x": "region", "y": "region"}, "two different columns"),
    ],
)
def test_bad_summaries_say_what_to_fix(df, kwargs, message):
    with pytest.raises(InvalidChartRequestError, match=message):
        build_chart(df, **kwargs)


def test_heatmap_counts_rows_per_pair(df):
    trace = build_chart(df, "heatmap", x="region", y="units")["data"][0]
    assert trace["x"] == ["East", "West"] and trace["y"] == ["1", "2", "3", "4"]
    assert sum(sum(row) for row in trace["z"]) == 4
