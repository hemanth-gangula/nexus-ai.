from pydantic import BaseModel, Field


class ForecastRequest(BaseModel):
    date_column: str
    metric_column: str
    periods_ahead: int = Field(default=3, ge=1, le=12)


class ForecastPointOut(BaseModel):
    period: str
    value: float
    kind: str
    lower_bound: float | None = None
    upper_bound: float | None = None


class ForecastEvaluationOut(BaseModel):
    method: str
    backtest_mae: float
    backtest_mape_percent: float | None


class ForecastResultOut(BaseModel):
    history: list[ForecastPointOut]
    forecast: list[ForecastPointOut]
    evaluation: ForecastEvaluationOut
    model: str
    warning: str | None


class AnomalyDetectionRequest(BaseModel):
    columns: list[str] = Field(min_length=1)
    contamination: float = Field(default=0.05, gt=0, lt=0.5)


class AnomalyOut(BaseModel):
    row_index: int
    anomaly_score: float
    values: dict[str, float]


class AnomalyDetectionResultOut(BaseModel):
    method: str
    columns_used: list[str]
    rows_evaluated: int
    rows_skipped_missing_values: int
    contamination: float
    anomaly_count: int
    anomalies: list[AnomalyOut]


class SegmentationRequest(BaseModel):
    columns: list[str] = Field(min_length=1)
    n_clusters: int = Field(default=3, ge=2, le=10)


class ClusterProfileOut(BaseModel):
    cluster_id: int
    size: int
    mean_values: dict[str, float]


class SegmentationResultOut(BaseModel):
    method: str
    columns_used: list[str]
    n_clusters: int
    rows_segmented: int
    rows_skipped_missing_values: int
    silhouette_score: float | None
    silhouette_score_explanation: str
    cluster_profiles: list[ClusterProfileOut]
    row_cluster_assignments: dict[str, int]
