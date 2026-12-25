import type { AnswerQualityFields } from "@/types/ai_observability";

export interface ExecutionLogEntryOut {
  agent: string;
  status: "ok" | "error" | "skipped";
  duration_ms: number;
  detail: string;
}

export interface AgentAskResponseOut extends AnswerQualityFields {
  blocked: boolean;
  blocked_reason: string | null;
  plan: string[];
  execution_log: ExecutionLogEntryOut[];
  data_engineer_result: Record<string, unknown> | null;
  sql_analyst_result: Record<string, unknown> | null;
  business_analyst_result: Record<string, unknown> | null;
  forecasting_result: Record<string, unknown> | null;
  rag_research_result: Record<string, unknown> | null;
  automation_result: Record<string, unknown> | null;
  final_answer: string | null;
  /** The standalone question the agents worked on, when a follow-up was rewritten. */
  resolved_question: string | null;
}
