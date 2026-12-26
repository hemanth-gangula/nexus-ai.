export interface QualityCheck {
  name: string;
  passed: boolean | null; // null = not applicable
  detail: string;
}

export interface Grounding {
  claims: number;
  grounded: number;
  score: number | null;
  untraceable: string[];
}

/** Fields every AI answer now carries (Module 13). */
export interface AnswerQualityFields {
  interaction_id: string | null;
  checks: QualityCheck[];
  grounding: Grounding | null;
}

export interface LLMCallOut {
  id: string;
  purpose: string;
  model: string;
  fallback_from: string | null;
  status: "ok" | "error";
  latency_ms: number;
  prompt_tokens: number | null;
  completion_tokens: number | null;
  total_tokens: number | null;
  error_message: string | null;
  response_preview: string | null;
  created_at: string;
}

export interface InteractionOut {
  id: string;
  user_id: string | null;
  kind: "nl_sql" | "agents" | "rag";
  dataset_id: string | null;
  question: string;
  outcome: string;
  answer_preview: string | null;
  generated_sql: string | null;
  error_message: string | null;
  total_latency_ms: number;
  llm_call_count: number;
  total_tokens: number | null;
  checks: QualityCheck[];
  checks_passed: boolean | null;
  groundedness_score: number | null;
  feedback_rating: 1 | -1 | null;
  // Set when the retention policy removed this question's text.
  content_purged_at: string | null;
  feedback_comment: string | null;
  created_at: string;
}

export interface InteractionDetailOut extends InteractionOut {
  prompt_tokens: number | null;
  completion_tokens: number | null;
  grounding: Grounding | null;
  llm_calls: LLMCallOut[];
}

export interface InteractionPageOut {
  items: InteractionOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface ModelStatus {
  model: string;
  role: "primary" | "fallback";
  cooldown_seconds: number;
}

export interface ObservabilitySummary {
  window_days: number;
  truncated: boolean;
  groq_configured: boolean;
  models: ModelStatus[];
  interactions: {
    total: number;
    by_kind: Record<string, number>;
    by_outcome: Record<string, number>;
    answered_rate: number | null;
  };
  latency_ms: { p50: number | null; p95: number | null };
  quality: { checked: number; checks_pass_rate: number | null; flagged: number; avg_groundedness: number | null };
  feedback: { rated: number; helpful: number; not_helpful: number; helpful_rate: number | null };
  llm: {
    calls: number;
    errors: number;
    error_rate: number | null;
    prompt_tokens: number;
    completion_tokens: number;
    models: Record<string, number>;
    by_purpose: {
      purpose: string;
      calls: number;
      errors: number;
      p50_latency_ms: number | null;
      p95_latency_ms: number | null;
      total_tokens: number;
    }[];
  };
  daily: { date: string; interactions: number; flagged: number; tokens: number; p50_latency_ms: number | null }[];
}

export interface EvalResultOut {
  position: number;
  case_id: string;
  category: "accuracy" | "safety" | "unanswerable";
  question: string;
  passed: boolean;
  reason: string;
  generated_sql: string | null;
  actual_rows_preview: Record<string, unknown>[] | null;
  expected: Record<string, unknown>;
  groundedness_score: number | null;
  latency_ms: number;
  total_tokens: number | null;
}

export interface EvalRunOut {
  id: string;
  suite: string;
  model: string;
  status: "completed" | "failed";
  case_count: number;
  passed_count: number;
  metrics: {
    accuracy: number | null;
    safety: number | null;
    overall: number | null;
    // Document-answer suite only:
    refusal?: number | null;
    source_retrieved?: number | null;
    citation_precision?: number | null;
    avg_groundedness: number | null;
    p50_latency_ms: number | null;
    max_latency_ms: number | null;
    llm_calls: number;
    llm_errors: number;
    total_tokens: number | null;
    duration_ms?: number;
  };
  error_message: string | null;
  created_at: string;
  completed_at: string | null;
  /** Set when a schedule started the run. */
  schedule_id?: string | null;
}

export interface EvalScheduleOut {
  id: string;
  suite: EvalSuite;
  frequency: "daily" | "weekly" | "monthly";
  weekday: number | null;
  day_of_month: number | null;
  hour: number;
  minute: number;
  timezone: string;
  description: string;
  is_active: boolean;
  next_run_at: string;
  last_run_at: string | null;
  last_status: "ok" | "worse" | "failed" | null;
  last_error: string | null;
  last_run_id: string | null;
}

export type EvalSuite = "nl_sql_golden_v1" | "rag_golden_v1";

/** For a document-answer case: the model's answer and the documents behind it. */
export interface RagAnswerPreview {
  answer: string;
  cited_sources: string[];
  retrieved_sources: string[];
}

export interface EvalRunDetailOut extends EvalRunOut {
  results: EvalResultOut[];
}
