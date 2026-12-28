import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ForecastRequest(BaseModel):
    date_column: str
    metric_column: str
    periods_ahead: int = Field(default=3, ge=1, le=12)
    method: Literal["linear_trend", "naive", "moving_average"] = "linear_trend"


class ForecastCompareRequest(BaseModel):
    date_column: str
    metric_column: str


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
    rolling_periods: int | None = None
    rolling_mae: float | None = None
    rolling_mape_percent: float | None = None
    rolling_points: list[dict[str, Any]] = []


class ForecastResultOut(BaseModel):
    history: list[ForecastPointOut]
    forecast: list[ForecastPointOut]
    evaluation: ForecastEvaluationOut
    model: str
    method: str = "linear_trend"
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


class ForecastMethodScoreOut(BaseModel):
    method: str
    model: str
    mae: float
    mape_percent: float | None
    periods: int


class ForecastCompareOut(BaseModel):
    metric_column: str
    date_column: str
    methods: list[ForecastMethodScoreOut]
    best_method: str
    explanation: str


class PredictionRequest(BaseModel):
    target_column: str = Field(min_length=1)
    # Input columns; empty means every other usable column.
    feature_columns: list[str] = Field(default_factory=list, max_length=200)
    method: Literal["auto", "logistic_regression", "linear_regression", "decision_tree"] = "auto"
    # For a yes/no column: the answer to predict the chance of (default: "Yes"-like, else the rarer one).
    positive_class: str | None = Field(default=None, max_length=200)


class PredictionDownloadRequest(PredictionRequest):
    # Score another dataset (for example current customers) with the model trained on this one.
    apply_to_dataset_id: uuid.UUID | None = None


class PredictionResultOut(BaseModel):
    task: Literal["classification", "regression"]
    target_column: str
    method: str
    method_label: str
    features_used: list[str]
    features_skipped: list[dict[str, str]]
    rows_used: int
    rows_missing_target: int
    sampled_from_rows: int | None
    train_rows: int
    test_rows: int
    metrics: dict[str, float | None]
    baseline_metrics: dict[str, float | None]
    comparison: list[dict[str, Any]]
    feature_importance: list[dict[str, Any]]
    summary: str
    sample_predictions: list[dict[str, Any]]
    classes: list[str] | None = None
    positive_class: str | None = None
    class_counts: dict[str, int] | None = None
    confusion_matrix: dict[str, Any] | None = None


class SaveModelRequest(BaseModel):
    kind: Literal["forecast", "anomaly", "segmentation", "prediction"]
    # Same fields as the matching run endpoint's body.
    parameters: dict[str, Any]
    name: str | None = Field(default=None, max_length=120)
    note: str = Field(default="", max_length=500)


class UpdateModelRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    note: str | None = Field(default=None, max_length=500)


class MLModelSummaryOut(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    created_by_user_id: uuid.UUID
    kind: str
    name: str
    target: str
    version: int
    method: str
    parameters: dict[str, Any]
    metrics: dict[str, Any]
    dataset_rows: int
    note: str
    created_at: datetime

    model_config = {"from_attributes": True}


class MLModelOut(MLModelSummaryOut):
    result: dict[str, Any]


class ForecastAccuracyOut(BaseModel):
    model_id: str
    against_dataset_id: str
    against_dataset_name: str
    periods_forecast: int
    periods_observed: int
    mae: float | None
    mape_percent: float | None
    expected_mae: float | None
    points: list[dict[str, Any]]
    note: str

