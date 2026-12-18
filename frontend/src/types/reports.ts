export interface ReportOut {
  id: string;
  dataset_id: string;
  format: "pdf" | "excel" | "csv" | "json";
  parameters: Record<string, unknown>;
  created_at: string;
}
