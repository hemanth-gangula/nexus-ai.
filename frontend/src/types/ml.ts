export interface ForecastPointOut {
  period: string;
  value: number;
  kind: "observed" | "forecast";
  lower_bound: number | null;
  upper_bound: number | null;
}

export interface ForecastResultOut {
  history: ForecastPointOut[];
  forecast: ForecastPointOut[];
  evaluation: { method: string; backtest_mae: number; backtest_mape_percent: number | null };
  model: string;
  warning: string | null;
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
