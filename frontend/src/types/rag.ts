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
  reranked: boolean;
  interaction_id: string | null;
  checks: QualityCheck[];
}
