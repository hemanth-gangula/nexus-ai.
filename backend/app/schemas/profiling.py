from typing import Literal

from pydantic import BaseModel


class ColumnStatistics(BaseModel):
    min: float
    max: float
    mean: float
    median: float
    std_dev: float
    outlier_count: int
    outlier_low: float | None = None
    outlier_high: float | None = None


class DistributionBinOut(BaseModel):
    label: str
    count: int
    # Numbers only: the bin's range (one value for a "values" bar).
    start: float | None = None
    end: float | None = None


class ColumnDistributionOut(BaseModel):
    """How the column's non-missing values are spread (app/profiling/distribution.py)."""

    kind: Literal["histogram", "values", "timeline", "top_values", "mostly_unique", "empty"]
    bins: list[DistributionBinOut]
    # top_values: rows whose value isn't among the bins, and how many such values.
    # mostly_unique: other_values is the number of different values.
    other_count: int = 0
    other_values: int = 0
    # timeline: day, month, year or decade.
    period: str | None = None


class ColumnProfileOut(BaseModel):
    name: str
    inferred_type: str
    row_count: int
    null_count: int
    null_percentage: float
    unique_count: int
    cardinality_ratio: float
    type_match_rate: float
    statistics: ColumnStatistics | None = None
    distribution: ColumnDistributionOut | None = None


class QualityScoreComponentOut(BaseModel):
    score: float
    explanation: str


class QualityScoreOut(BaseModel):
    overall_score: float
    components: dict[str, QualityScoreComponentOut]


class DatasetProfileOut(BaseModel):
    dataset_id: str
    row_count: int
    column_count: int
    duplicate_row_count: int
    columns: list[ColumnProfileOut]
    quality_score: QualityScoreOut
