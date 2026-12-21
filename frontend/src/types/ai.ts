import type { AnswerQualityFields } from "@/types/ai_observability";

export interface AskResponseOut extends AnswerQualityFields {
  blocked: boolean;
  blocked_reason: string | null;
  question: string;
  generated_sql: string | null;
  validated_sql: string | null;
  sql_rejected: boolean | null;
  rejection_reason: string | null;
  execution_failed: boolean | null;
  execution_error: string | null;
  columns: string[] | null;
  rows: Record<string, unknown>[] | null;
  row_count: number | null;
  explanation: string | null;
}
