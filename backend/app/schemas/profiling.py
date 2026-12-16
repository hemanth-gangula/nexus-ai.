from pydantic import BaseModel


class ColumnStatistics(BaseModel):
    min: float
    max: float
    mean: float
    median: float
    std_dev: float
    outlier_count: int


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
