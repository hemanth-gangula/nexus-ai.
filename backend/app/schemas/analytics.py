from typing import Any

from pydantic import BaseModel, Field


class DescriptiveStatsOut(BaseModel):
    numeric_columns: dict[str, dict[str, float]]


class CorrelationMatrixOut(BaseModel):
    columns: list[str]
    values: list[list[float | None]]


class DatasetSummaryOut(BaseModel):
    dataset_id: str
    descriptive_stats: DescriptiveStatsOut
    correlation_matrix: CorrelationMatrixOut


class KpiRequest(BaseModel):
    metric_column: str
    groupby_column: str | None = None
    date_column: str | None = None


class PeriodComparisonOut(BaseModel):
    current_period: str
    current_value: float
    previous_period: str
    previous_value: float
    growth_rate_percent: float | None
    trend: str


class ContributorOut(BaseModel):
    group: str
    previous_value: float
    current_value: float
    delta: float
    pct_change: float | None


class KpiResultOut(BaseModel):
    metric_column: str
    total: float
    mean: float
    row_count: int
    breakdown: dict[str, float] | None
    period_comparison: PeriodComparisonOut | None
    top_contributors_to_change: list[ContributorOut] | None = None


class ChartRequest(BaseModel):
    chart_type: str
    x: str | None = None
    y: str | None = None
    color: str | None = None
    nbins: int | None = Field(default=None, ge=2, le=200)
    # bar/line/pie only: summarise y per x first (sum | mean | count | min | max)
    agg: str | None = None


class ChartOut(BaseModel):
    figure: dict[str, Any]
