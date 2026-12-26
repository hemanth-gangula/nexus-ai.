export interface ReportOut {
  id: string;
  dataset_id: string;
  format: "pdf" | "excel" | "csv" | "json";
  parameters: Record<string, unknown>;
  created_at: string;
}

export type ReportFrequency = "daily" | "weekly" | "monthly";

export interface ReportScheduleOut {
  id: string;
  dataset_id: string;
  dataset_name: string | null;
  created_by_user_id: string;
  created_by_email: string | null;
  format: ReportOut["format"];
  parameters: Record<string, unknown>;
  frequency: ReportFrequency;
  weekday: number | null;
  day_of_month: number | null;
  hour: number;
  minute: number;
  timezone: string;
  /** e.g. "Every Monday at 09:00 (Asia/Kolkata)" */
  description: string;
  is_active: boolean;
  next_run_at: string;
  last_run_at: string | null;
  last_status: "ok" | "failed" | null;
  last_error: string | null;
  last_report_id: string | null;
  created_at: string;
}
