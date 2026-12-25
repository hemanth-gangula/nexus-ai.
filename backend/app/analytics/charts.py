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


# Bar, line and pie charts can summarise y per x (and per color) first, so a
# chart shows one total per group instead of one mark per raw row.
SUPPORTED_AGGREGATIONS = {"sum", "mean", "count", "min", "max"}
_AGG_LABEL = {"sum": "Total", "mean": "Average", "count": "Count", "min": "Smallest", "max": "Largest"}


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


def _summarise(
    df: pd.DataFrame, x: str, y: str | None, color: str | None, agg: str
) -> tuple[pd.DataFrame, str, dict[str, str]]:
    """One row per x (and color) with y summarised; returns the frame, the value column and its label."""
    keys = [x] + ([color] if color and color != x else [])
    if agg == "count":
        out = df.groupby(keys, dropna=False).size().reset_index(name="count")
        return out, "count", {"count": "Count of rows"}
    if not y:
        raise InvalidChartRequestError(f"Choose the column to {_AGG_LABEL[agg].lower()}")
    if y in keys:
        raise InvalidChartRequestError("Choose a different column for the values than for the groups")
    values = pd.to_numeric(df[y], errors="coerce")
    if values.notna().sum() == 0:
        raise InvalidChartRequestError(f"'{y}' has no numbers to {_AGG_LABEL[agg].lower()}")
    out = df.assign(**{y: values}).groupby(keys, dropna=False)[y].agg(agg).reset_index()
    return out, y, {y: f"{_AGG_LABEL[agg]} {y}"}


def build_chart(
    df: pd.DataFrame,
    chart_type: str,
    x: str | None = None,
    y: str | None = None,
    color: str | None = None,
    nbins: int | None = None,
    agg: str | None = None,
) -> dict:
    if chart_type not in SUPPORTED_CHART_TYPES:
        raise UnsupportedChartTypeError(
            f"Unsupported chart_type '{chart_type}'. Supported: {sorted(SUPPORTED_CHART_TYPES)}"
        )
    if agg is not None and agg not in SUPPORTED_AGGREGATIONS:
        raise InvalidChartRequestError(f"Unknown summary '{agg}'. Supported: {sorted(SUPPORTED_AGGREGATIONS)}")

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

    labels: dict[str, str] = {}
    if agg and chart_type in ("bar", "line", "pie"):
        if not x:
            raise InvalidChartRequestError(f"'{chart_type}' requires x")
        df, y, labels = _summarise(df, x, y, None if chart_type == "pie" else color, agg)

    if chart_type == "bar":
        if not x or not y:
            raise InvalidChartRequestError("'bar' requires both x and y")
        fig = px.bar(df, x=x, y=y, color=color, labels=labels)
    elif chart_type == "line":
        if not x or not y:
            raise InvalidChartRequestError("'line' requires both x and y")
        fig = px.line(df.sort_values(x), x=x, y=y, color=color, labels=labels, markers=True)
    elif chart_type == "pie":
        if not x or not y:
            raise InvalidChartRequestError("'pie' requires names (x) and values (y)")
        fig = px.pie(df, names=x, values=y, labels=labels)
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
        if x == y:
            raise InvalidChartRequestError("Choose two different columns for a heatmap")
        pivot = df.pivot_table(index=y, columns=x, aggfunc="size", fill_value=0)
        fig = go.Figure(data=go.Heatmap(
            z=pivot.values, x=[str(v) for v in pivot.columns], y=[str(v) for v in pivot.index],
            colorscale="Blues", hovertemplate=f"{x}: %{{x}}<br>{y}: %{{y}}<br>Rows: %{{z}}<extra></extra>",
        ))
        fig.update_layout(xaxis_title=x, yaxis_title=y)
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
