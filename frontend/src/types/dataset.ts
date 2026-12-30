export interface ColumnOut {
  name: string;
  position: number;
  inferred_type: string;
  null_count: number;
  unique_count: number;
  sample_values: string[];
}

/** Where a dataset came from, as people say it. */
export const SOURCE_LABEL: Record<DatasetOut["source_type"], string> = {
  csv: "CSV",
  excel: "Excel",
  postgres: "PostgreSQL",
  api: "Web API",
};

/** A database or API import's first rows, before anything is saved. */
export interface RemotePreviewOut {
  source: string;
  columns: string[];
  rows: Record<string, string | number | boolean | null>[];
  /** Known for an API answer (read whole); null for a database preview. */
  total_rows: number | null;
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

/** A dataset already made from the same file (and, for a workbook, the same sheet). */
export interface DuplicateDatasetOut {
  id: string;
  name: string;
  sheet_name: string | null;
  row_count: number;
  created_at: string;
  uploaded_by: string | null;
}

export interface ImportResultOut {
  dataset: DatasetOut | null;
  import_record: ImportRecordOut;
  error_report: { row_index: number; column: string | null; message: string }[];
  /** Other datasets made from the same file, newest first. */
  duplicates: DuplicateDatasetOut[];
}

/** What deleting a dataset takes with it (GET /ingestion/datasets/{id}/deletion-impact). */
export interface DatasetDeletionImpactOut {
  reports: number;
  report_schedules: number;
  alert_rules: number;
  chats: number;
  ml_models: number;
  saved_analyses: number;
  transformations: number;
  /** Datasets made from this one; while there are any it can't be deleted. */
  derived_datasets: { id: string; name: string }[];
  /** An admin, or the analyst who uploaded it. */
  can_delete: boolean;
}
