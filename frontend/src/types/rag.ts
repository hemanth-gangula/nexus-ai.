import type { QualityCheck } from "@/types/ai_observability";

export interface DocumentOut {
  id: string;
  filename: string;
  status: "processing" | "ready" | "failed";
  chunk_count: number;
  error_message: string;
  created_at: string;
}

export interface CitationOut {
  document_id: string | null;
  document_name: string | null;
  page_number: number | null;
  chunk_index: number | null;
}

export interface SearchResultChunkOut {
  document_id: string;
  document_name: string;
  chunk_index: number;
  page_number: number | null;
  text: string;
  semantic_score: number;
  keyword_score: number;
  combined_score: number;
  rerank_score: number | null;
}

export interface SearchResponseOut {
  query: string;
  results: SearchResultChunkOut[];
  citations: CitationOut[];
  reranked: boolean;
}

/** One document an answer drew on: its excerpt numbers, and which the answer cites. */
export interface DocumentUsedOut {
  document_id: string;
  document_name: string;
  excerpts: number[];
  cited: number[];
}

export interface AskDocumentsResponseOut {
  question: string;
  blocked: boolean;
  blocked_reason: string | null;
  /** No document text could be retrieved, so the model was not asked. */
  no_excerpts: boolean;
  answer: string | null;
  /** Numbered 1..n in the order the model saw them; the answer cites them as [n]. */
  excerpts: SearchResultChunkOut[];
  cited_excerpts: number[];
  invalid_citations: number[];
  /** The documents the excerpts came from, in order of first appearance. */
  documents: DocumentUsedOut[];
  reranked: boolean;
  interaction_id: string | null;
  checks: QualityCheck[];
}

export type RetrievalMode = "semantic" | "keyword" | "hybrid" | "hybrid_rerank";
export type RetrievalMetric = "hit_rate" | "recall" | "precision" | "mrr" | "ndcg";

export interface EvalCaseOut {
  id: string;
  question: string;
  expected_text: string;
  document_id: string | null;
  created_at: string;
  relevant_passages: number;
}

export interface EvalCaseModeScore {
  hit: boolean;
  recall: number;
  precision: number;
  reciprocal_rank: number;
  ndcg: number;
  first_relevant_rank: number | null;
}

export interface EvalCaseResult {
  case_id: string;
  question: string;
  expected_text: string;
  relevant_passages: number;
  modes: Partial<Record<RetrievalMode, EvalCaseModeScore>>;
  retrieved: { document_name: string; chunk_index: number; page_number: number | null; relevant: boolean }[];
}

export interface EvalRunSummaryOut {
  id: string;
  created_by_user_id: string;
  k: number;
  cases_scored: number;
  cases_skipped: number;
  passages: number;
  summary: Record<RetrievalMode, Record<RetrievalMetric, number | null>>;
  created_at: string;
}

export interface EvalRunOut extends EvalRunSummaryOut {
  cases: EvalCaseResult[];
  modes: Record<RetrievalMode, string>;
}
