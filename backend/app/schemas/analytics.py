import uuid
from datetime import datetime
from typing import Any, Literal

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


class SaveAnalysisRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    note: str = Field(default="", max_length=500)
    kind: Literal["kpi", "chart"]
    # A KpiRequest for "kpi", a ChartRequest for "chart".
    settings: dict[str, Any]


class UpdateAnalysisRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    note: str | None = Field(default=None, max_length=500)


class SavedAnalysisOut(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    dataset_name: str
    name: str
    note: str
    kind: str
    settings: dict[str, Any]
    created_by_user_id: uuid.UUID
    created_by_name: str | None
    created_at: datetime
    updated_at: datetime
    # The person asking may rename or delete it: whoever saved it, or an admin.
    can_edit: bool
    # How many dashboards show it (deleting it removes it from them).
    dashboards: int = 0


class SavedAnalysesOut(BaseModel):
    saved: list[SavedAnalysisOut]
    # Saved on other datasets, but every column they use is in this one too.
    from_other_datasets: list[SavedAnalysisOut]
