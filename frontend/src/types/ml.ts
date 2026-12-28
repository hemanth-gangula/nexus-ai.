export interface ForecastPointOut {
  period: string;
  value: number;
  kind: "observed" | "forecast";
  lower_bound: number | null;
  upper_bound: number | null;
}

export type ForecastMethod = "linear_trend" | "naive" | "moving_average";

export const FORECAST_METHOD_LABEL: Record<ForecastMethod, string> = {
  linear_trend: "Linear trend",
  naive: "Naive (last value)",
  moving_average: "Moving average (3)",
};

export interface ForecastResultOut {
  history: ForecastPointOut[];
  forecast: ForecastPointOut[];
  evaluation: {
    method: string;
    backtest_mae: number;
    backtest_mape_percent: number | null;
    rolling_periods: number | null;
    rolling_mae: number | null;
    rolling_mape_percent: number | null;
  };
  model: string;
  method: ForecastMethod;
  warning: string | null;
}

export interface ForecastCompareOut {
  metric_column: string;
  date_column: string;
  methods: { method: ForecastMethod; model: string; mae: number; mape_percent: number | null; periods: number }[];
  best_method: ForecastMethod;
  explanation: string;
}

export type ModelKind = "forecast" | "anomaly" | "segmentation" | "prediction";

export interface MLModelSummary {
  id: string;
  dataset_id: string;
  created_by_user_id: string;
  kind: ModelKind;
  name: string;
  target: string;
  version: number;
  method: string;
  parameters: Record<string, unknown>;
  // Numbers, except a prediction's "task" (classification | regression).
  metrics: Record<string, number | string | null>;
  dataset_rows: number;
  note: string;
  created_at: string;
}

export interface MLModelFull extends MLModelSummary {
  result: Record<string, unknown>;
}

export interface ForecastAccuracyOut {
  model_id: string;
  against_dataset_id: string;
  against_dataset_name: string;
  periods_forecast: number;
  periods_observed: number;
  mae: number | null;
  mape_percent: number | null;
  expected_mae: number | null;
  points: { period: string; predicted: number; actual: number | null; error?: number; within_interval?: boolean }[];
  note: string;
}

export interface AnomalyOut {
  row_index: number;
  anomaly_score: number;
  values: Record<string, number>;
}

export interface AnomalyDetectionResultOut {
  method: string;
  columns_used: string[];
  rows_evaluated: number;
  anomaly_count: number;
  anomalies: AnomalyOut[];
}

export interface ClusterProfileOut {
  cluster_id: number;
  size: number;
  mean_values: Record<string, number>;
}

export interface SegmentationResultOut {
  method: string;
  n_clusters: number;
  rows_segmented: number;
  silhouette_score: number | null;
  silhouette_score_explanation: string;
  cluster_profiles: ClusterProfileOut[];
}

export type PredictionMethod = "auto" | "logistic_regression" | "linear_regression" | "decision_tree";

export const PREDICTION_METHOD_LABEL: Record<string, string> = {
  logistic_regression: "Logistic regression",
  linear_regression: "Linear regression",
  decision_tree: "Decision tree",
};

export interface PredictionRequest {
  target_column: string;
  feature_columns: string[];
  method: PredictionMethod;
  positive_class: string | null;
}

export interface PredictionScores {
  accuracy?: number | null;
  precision?: number | null;
  recall?: number | null;
  f1?: number | null;
  roc_auc?: number | null;
  mae?: number | null;
  rmse?: number | null;
  r2?: number | null;
}

export interface PredictionResultOut {
  task: "classification" | "regression";
  target_column: string;
  method: string;
  method_label: string;
  features_used: string[];
  features_skipped: { column: string; reason: string }[];
  rows_used: number;
  rows_missing_target: number;
  sampled_from_rows: number | null;
  train_rows: number;
  test_rows: number;
  metrics: PredictionScores;
  baseline_metrics: PredictionScores;
  comparison: (PredictionScores & { method: string; label: string; chosen: boolean })[];
  feature_importance: { column: string; importance: number | null; effect: string | null }[];
  summary: string;
  sample_predictions: { row_index: number; actual: string | number; predicted: string | number; probability?: number }[];
  classes?: string[] | null;
  positive_class?: string | null;
  class_counts?: Record<string, number> | null;
  confusion_matrix?: { labels: string[]; matrix: number[][] } | null;
}
