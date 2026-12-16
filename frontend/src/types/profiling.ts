export interface ColumnStatistics {
  min: number;
  max: number;
  mean: number;
  median: number;
  std_dev: number;
  outlier_count: number;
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
