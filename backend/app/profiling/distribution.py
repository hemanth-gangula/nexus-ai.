"""How each column's values are spread, for the Profile page's small charts.

One shape per kind of column, all as a list of labelled counts:
- numbers with few different values (ratings, counts of calls): one bar per
  value ("values");
- other numbers: equal-width bins with round edges ("histogram");
- dates: counts per day, month, year or decade, with empty periods kept so
  gaps show ("timeline");
- text and true/false: the most common values, largest first, and how many
  rows the rest cover ("top_values");
- text where nearly every value is different, such as names or IDs: no bars,
  since every bar would be 1 ("mostly_unique");
- no values at all ("empty").

Missing values are left out of every chart; the profile reports them as
"Null %".
"""

import math

import numpy as np
import pandas as pd

MAX_BINS = 20
MIN_BINS = 5
MAX_DISTINCT_AS_VALUES = 20
TOP_VALUES = 10
LABEL_LENGTH = 60


def _nice_step(raw: float) -> float:
    """The round step (1, 2, 2.5 or 5 times a power of ten) at or above `raw`."""
    if raw <= 0:
        return 1.0
    power = 10 ** math.floor(math.log10(raw))
    for multiple in (1, 2, 2.5, 5, 10):
        if raw <= multiple * power * (1 + 1e-9):
            return multiple * power
    return 10 * power


def _number(value: float) -> str:
    if float(value).is_integer():
        return f"{int(value):,}"
    text = f"{value:,.4f}".rstrip("0").rstrip(".")
    return text


def _empty() -> dict:
    return {"kind": "empty", "bins": [], "other_count": 0, "other_values": 0, "period": None}


def _shape(kind: str, bins: list[dict], other_count: int = 0, other_values: int = 0, period: str | None = None) -> dict:
    return {"kind": kind, "bins": bins, "other_count": other_count, "other_values": other_values, "period": period}


def numeric_distribution(values: pd.Series, inferred_type: str) -> dict:
    numbers = pd.to_numeric(values, errors="coerce").dropna()
    numbers = numbers[np.isfinite(numbers)]
    if numbers.empty:
        return _empty()

    distinct = numbers.nunique()
    whole = bool((numbers % 1 == 0).all())
    if distinct == 1 or (distinct <= MAX_DISTINCT_AS_VALUES and (whole or distinct <= 12)):
        counts = numbers.value_counts().sort_index()
        bins = [
            {"label": _number(v), "count": int(c), "start": float(v), "end": float(v)} for v, c in counts.items()
        ]
        return _shape("values", bins)

    low, high = float(numbers.min()), float(numbers.max())
    target = min(MAX_BINS, max(MIN_BINS, math.ceil(math.sqrt(len(numbers)))))
    step = _nice_step((high - low) / target)
    if whole:
        step = max(1.0, math.ceil(step))
    start = math.floor(low / step) * step
    edges = [start]
    while edges[-1] < high:
        edges.append(edges[-1] + step)
    # Round away float noise (0.30000000000000004) so labels and edges agree.
    edges = [round(e, 10) for e in edges]
    counts, _ = np.histogram(numbers.to_numpy(dtype=float), bins=edges)
    last = len(counts) - 1
    bins = []
    for i, (a, b, c) in enumerate(zip(edges[:-1], edges[1:], counts)):
        if whole:
            # Whole numbers: say which values the bar holds. Each bin stops
            # before its upper edge, except the last, which ends at the maximum.
            top = int(b) if i == last and high == b else int(b) - 1
            label = _number(a) if top == a else f"{_number(a)}–{_number(top)}"
        else:
            # Each bin holds values up to, not including, its upper edge; the last holds the maximum too.
            label = f"{_number(a)} to {_number(b)}" if i == last else f"{_number(a)} to under {_number(b)}"
        bins.append({"label": label, "count": int(c), "start": float(a), "end": float(b)})
    return _shape("histogram", bins)


def date_distribution(values: pd.Series) -> dict:
    dates = pd.to_datetime(values, errors="coerce", format="mixed", utc=True).dropna()
    if dates.empty:
        return _empty()
    dates = dates.dt.tz_convert(None)
    span_days = (dates.max() - dates.min()).days
    if span_days <= 62:
        period, code, label = "day", "D", "%Y-%m-%d"
    elif span_days <= 5 * 366:
        period, code, label = "month", "M", "%b %Y"
    elif dates.dt.year.max() - dates.dt.year.min() <= 60:
        period, code, label = "year", "Y", "%Y"
    else:
        decades = (dates.dt.year // 10) * 10
        counts = decades.value_counts()
        bins = [
            {"label": f"{d}s", "count": int(counts.get(d, 0)), "start": None, "end": None}
            for d in range(int(decades.min()), int(decades.max()) + 10, 10)
        ]
        return _shape("timeline", bins, period="decade")

    periods = dates.dt.to_period(code)
    counts = periods.value_counts()
    full = pd.period_range(periods.min(), periods.max(), freq=code)
    bins = [
        {"label": p.strftime(label), "count": int(counts.get(p, 0)), "start": None, "end": None} for p in full
    ]
    return _shape("timeline", bins, period=period)


def category_distribution(values: pd.Series) -> dict:
    present = values.dropna()
    if present.empty:
        return _empty()
    text = present.astype(str)
    counts = text.value_counts()
    if len(counts) > 50 and len(counts) / len(text) > 0.5:
        return _shape("mostly_unique", [], other_values=int(len(counts)))
    top = counts.head(TOP_VALUES)
    bins = [
        {"label": str(v)[:LABEL_LENGTH], "count": int(c), "start": None, "end": None} for v, c in top.items()
    ]
    rest = counts.iloc[TOP_VALUES:]
    return _shape("top_values", bins, other_count=int(rest.sum()), other_values=int(len(rest)))


def column_distribution(series: pd.Series, inferred_type: str) -> dict:
    if series.dropna().empty:
        return _empty()
    if inferred_type in ("integer", "float"):
        return numeric_distribution(series.dropna(), inferred_type)
    if inferred_type == "datetime":
        return date_distribution(series.dropna())
    return category_distribution(series)
