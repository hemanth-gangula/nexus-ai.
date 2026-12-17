import type { DatasetOut } from "@/types/dataset";

export interface TransformationStep {
  type: string;
  params: Record<string, unknown>;
}

export interface PreviewResponseOut {
  columns: string[];
  rows: Record<string, unknown>[];
  row_count_before: number;
  row_count_after: number;
  step_summaries: string[];
}

export interface ApplyResponseOut {
  dataset: DatasetOut;
  transformation_history_id: string;
  step_summaries: string[];
}

export interface TransformationHistoryOut {
  id: string;
  source_dataset_id: string;
  result_dataset_id: string;
  steps: TransformationStep[];
  step_summaries: string[];
  row_count_before: number;
  row_count_after: number;
  created_at: string;
}
