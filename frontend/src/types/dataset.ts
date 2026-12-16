export interface ColumnOut {
  name: string;
  position: number;
  inferred_type: string;
  null_count: number;
  unique_count: number;
  sample_values: string[];
}

export interface DatasetOut {
  id: string;
  name: string;
  source_type: "csv" | "excel" | "postgres" | "api";
  original_filename: string;
  status: "processing" | "ready" | "failed";
  row_count: number;
  column_count: number;
  created_at: string;
  columns: ColumnOut[];
}

export interface ImportRecordOut {
  id: string;
  dataset_id: string | null;
  filename: string;
  status: string;
  total_rows: number;
  valid_rows: number;
  error_count: number;
  message: string;
  created_at: string;
}

export interface ImportResultOut {
  dataset: DatasetOut | null;
  import_record: ImportRecordOut;
  error_report: { row_index: number; column: string | null; message: string }[];
}
