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
