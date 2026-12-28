export interface ColumnStatistics {
  min: number;
  max: number;
  mean: number;
  median: number;
  std_dev: number;
  outlier_count: number;
  /** Values below outlier_low or above outlier_high count as outliers. */
  outlier_low: number | null;
  outlier_high: number | null;
}

export interface DistributionBinOut {
  label: string;
  count: number;
  /** Numbers only: the bin's range (one value for a "values" bar). */
  start: number | null;
  end: number | null;
}

/** How a column's non-missing values are spread (backend app/profiling/distribution.py). */
export interface ColumnDistributionOut {
  kind: "histogram" | "values" | "timeline" | "top_values" | "mostly_unique" | "empty";
  bins: DistributionBinOut[];
  /** top_values: rows whose value isn't among the bins, and how many such values. */
  other_count: number;
  /** mostly_unique: the number of different values. */
  other_values: number;
  /** timeline: day, month, year or decade. */
  period: string | null;
}

export interface ColumnProfileOut {
  name: string;
  inferred_type: string;
  row_count: number;
  null_count: number;
  null_percentage: number;
  unique_count: number;
  cardinality_ratio: number;
  type_match_rate: number;
  statistics: ColumnStatistics | null;
  distribution: ColumnDistributionOut | null;
}

export interface QualityScoreComponentOut {
  score: number;
  explanation: string;
}

export interface QualityScoreOut {
  overall_score: number;
  components: Record<string, QualityScoreComponentOut>;
}

export interface DatasetProfileOut {
  dataset_id: string;
  row_count: number;
  column_count: number;
  duplicate_row_count: number;
  columns: ColumnProfileOut[];
  quality_score: QualityScoreOut;
}
