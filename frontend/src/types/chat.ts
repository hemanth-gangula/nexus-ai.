import type { QualityCheck } from "@/types/ai_observability";
import type { DatasetOut } from "@/types/dataset";

export interface ChatConversation {
  id: string;
  dataset_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

export interface AnswerData {
  question?: string;
  sql?: string;
  columns?: string[];
  rows?: Record<string, unknown>[];
  row_count?: number;
  truncated?: boolean;
  checks?: QualityCheck[];
  reason?: string;
}

export interface ChangeData {
  steps: { type: string; params: Record<string, unknown> }[];
  step_summaries: string[];
  row_count_before: number;
  row_count_after: number;
  column_count_before: number;
  column_count_after: number;
  preview_columns: string[];
  preview_rows: Record<string, unknown>[];
  result_dataset_id?: string;
  result_dataset_name?: string;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  kind: "text" | "answer" | "change" | "reply" | "error";
  content: string;
  data: AnswerData & Partial<ChangeData>;
  status: "proposed" | "applied" | "cancelled" | null;
  interaction_id: string | null;
  created_at: string;
}

export interface ChatSendResponse {
  conversation: ChatConversation;
  messages: ChatMessage[];
}

export interface ChatApplyResponse {
  message: ChatMessage;
  dataset: DatasetOut;
}

export interface ChatSuggestion {
  text: string;
  hint: string | null;
  kind: "question" | "change";
}
