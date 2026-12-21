import json

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.utils import PlotlyJSONEncoder

SUPPORTED_CHART_TYPES = {
    "bar",
    "line",
    "pie",
    "histogram",
    "scatter",
    "box",
    "heatmap",
    "correlation_heatmap",
}


class UnsupportedChartTypeError(Exception):
    pass


class InvalidChartRequestError(Exception):
    pass


def _to_json_safe(fig: go.Figure) -> dict:
    # plotly figures can contain numpy arrays, which json.dumps can't handle
    # directly - PlotlyJSONEncoder knows how to serialize them, then we
    # round-trip through json.loads to get a plain JSON-safe dict for the
    # API response (never hand back a raw numpy-containing object).
    return json.loads(json.dumps(fig.to_plotly_json(), cls=PlotlyJSONEncoder))


def _require_columns(df: pd.DataFrame, *columns: str | None) -> None:
    for col in columns:
        if col is not None and col not in df.columns:
            raise InvalidChartRequestError(f"Column '{col}' does not exist in this dataset")


def build_chart(
    df: pd.DataFrame,
    chart_type: str,
    x: str | None = None,
    y: str | None = None,
    color: str | None = None,
    nbins: int | None = None,
) -> dict:
    if chart_type not in SUPPORTED_CHART_TYPES:
        raise UnsupportedChartTypeError(
            f"Unsupported chart_type '{chart_type}'. Supported: {sorted(SUPPORTED_CHART_TYPES)}"
        )

    if chart_type in ("correlation_heatmap",):
        numeric_df = df.select_dtypes(include="number")
        if numeric_df.shape[1] < 2:
            raise InvalidChartRequestError("Need at least 2 numeric columns for a correlation heatmap")
        corr = numeric_df.corr(numeric_only=True).round(4)
        fig = go.Figure(
            data=go.Heatmap(z=corr.values, x=list(corr.columns), y=list(corr.columns), colorscale="RdBu", zmid=0)
        )
        fig.update_layout(title="Correlation matrix")
        return _to_json_safe(fig)

    _require_columns(df, x, y, color)

    if chart_type == "bar":
        if not x or not y:
            raise InvalidChartRequestError("'bar' requires both x and y")
        fig = px.bar(df, x=x, y=y, color=color)
    elif chart_type == "line":
        if not x or not y:
            raise InvalidChartRequestError("'line' requires both x and y")
        fig = px.line(df.sort_values(x), x=x, y=y, color=color)
    elif chart_type == "pie":
        if not x or not y:
            raise InvalidChartRequestError("'pie' requires names (x) and values (y)")
        fig = px.pie(df, names=x, values=y)
    elif chart_type == "histogram":
        if not x:
            raise InvalidChartRequestError("'histogram' requires x")
        fig = px.histogram(df, x=x, color=color, nbins=nbins)
    elif chart_type == "scatter":
        if not x or not y:
            raise InvalidChartRequestError("'scatter' requires both x and y")
        fig = px.scatter(df, x=x, y=y, color=color)
    elif chart_type == "box":
        if not y:
            raise InvalidChartRequestError("'box' requires y")
        fig = px.box(df, x=x, y=y, color=color)
    elif chart_type == "heatmap":
        if not x or not y:
            raise InvalidChartRequestError("'heatmap' requires both x and y")
        pivot = df.pivot_table(index=y, columns=x, aggfunc="size", fill_value=0)
        fig = go.Figure(data=go.Heatmap(z=pivot.values, x=list(pivot.columns), y=list(pivot.index)))
    else:  # pragma: no cover - guarded by SUPPORTED_CHART_TYPES membership check above
        raise UnsupportedChartTypeError(chart_type)

    return _to_json_safe(fig)


def warm_up_charts() -> None:
    """Build every chart type once on a tiny frame.

    Plotly imports hundreds of small validator modules lazily, on the first
    figure that touches them: the first chart in a process took 11s here (on
    this OneDrive folder; 0.1s after). Called at startup so no user request
    pays that cost (BUG_FIX_LOG #20).
    """
    df = pd.DataFrame({"g": ["a", "b", "a"], "x": [1.0, 2.0, 3.0], "y": [3.0, 1.0, 2.0]})
    for chart_type in sorted(SUPPORTED_CHART_TYPES):
        build_chart(df, chart_type, x="g" if chart_type in ("bar", "pie", "box", "heatmap") else "x", y="y", color="g")
