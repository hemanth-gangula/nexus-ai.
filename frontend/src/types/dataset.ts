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
  /** Excel only: the sheet the data was imported from. */
  sheet_name: string | null;
  status: "processing" | "ready" | "failed";
  row_count: number;
  column_count: number;
  created_at: string;
  columns: ColumnOut[];
}

export interface ExcelSheetOut {
  name: string;
  rows: number;
  columns: number;
  column_names: string[];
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
  /** Flagged rows by kind; "other" is e.g. a file that couldn't be read. */
  problem_counts: { duplicate: number; empty: number; other: number };
}

export interface ImportResultOut {
  dataset: DatasetOut | null;
  import_record: ImportRecordOut;
  error_report: { row_index: number; column: string | null; message: string }[];
}
