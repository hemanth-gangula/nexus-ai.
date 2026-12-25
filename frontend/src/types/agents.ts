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
  /** The saved chat this turn was added to, if any. */
  conversation_id: string | null;
}

export interface AgentConversation {
  id: string;
  title: string;
  turn_count: number;
  created_at: string;
  updated_at: string;
}

export interface AgentTurnOut {
  id: string;
  question: string;
  dataset_id: string | null;
  dataset_name: string | null;
  created_at: string;
  result: AgentAskResponseOut;
}

export interface AgentConversationDetail extends AgentConversation {
  turns: AgentTurnOut[];
}
