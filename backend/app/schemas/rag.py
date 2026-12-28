import uuid
from typing import Any
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.document import DocumentStatus


class DocumentOut(BaseModel):
    id: uuid.UUID
    filename: str
    status: DocumentStatus
    chunk_count: int
    error_message: str
    created_at: datetime

    model_config = {"from_attributes": True}


class SearchRequest(BaseModel):
    query: str
    document_ids: list[uuid.UUID] | None = None
    top_k: int = 5
    use_reranker: bool = True


class CitationOut(BaseModel):
    document_id: str | None
    document_name: str | None
    page_number: int | None
    chunk_index: int | None


class SearchResultChunkOut(BaseModel):
    document_id: str
    document_name: str
    chunk_index: int
    page_number: int | None
    text: str
    semantic_score: float
    keyword_score: float
    combined_score: float
    rerank_score: float | None = None


class SearchResponseOut(BaseModel):
    query: str
    results: list[SearchResultChunkOut]
    citations: list[CitationOut]
    reranked: bool


class AskDocumentsRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    # Only these documents; with two or more, each one gets at least one excerpt.
    document_ids: list[uuid.UUID] | None = Field(default=None, max_length=10)
    top_k: int = Field(default=5, ge=1, le=10)


class DocumentUsedOut(BaseModel):
    """One document an answer drew on: its excerpt numbers, and which of
    those the answer cites."""

    document_id: str
    document_name: str
    excerpts: list[int]
    cited: list[int]


class AskDocumentsResponseOut(BaseModel):
    question: str
    blocked: bool
    blocked_reason: str | None = None
    # True when no document text could be retrieved; the model is not called.
    no_excerpts: bool
    answer: str | None = None
    # Numbered 1..n in the order the model saw them; the answer cites them as [n].
    excerpts: list[SearchResultChunkOut]
    cited_excerpts: list[int]
    invalid_citations: list[int]
    # The documents the excerpts came from, in order of first appearance.
    documents: list[DocumentUsedOut] = []
    reranked: bool = False
    interaction_id: uuid.UUID | None = None
    checks: list[dict[str, Any]] = []
    grounding: dict[str, Any] | None = None


class EvalCaseCreate(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    expected_text: str = Field(min_length=3, max_length=500)
    document_id: uuid.UUID | None = None


class EvalCaseOut(BaseModel):
    id: uuid.UUID
    question: str
    expected_text: str
    document_id: uuid.UUID | None
    created_at: datetime
    # Passages that contain the expected text right now.
    relevant_passages: int = 0

    model_config = {"from_attributes": True}


class EvalRunRequest(BaseModel):
    k: int = Field(default=5, ge=1, le=10)


class EvalRunSummaryOut(BaseModel):
    id: uuid.UUID
    created_by_user_id: uuid.UUID
    k: int
    cases_scored: int
    cases_skipped: int
    passages: int
    summary: dict[str, dict[str, float | None]]
    created_at: datetime

    model_config = {"from_attributes": True}


class EvalRunOut(EvalRunSummaryOut):
    cases: list[dict[str, Any]]
    modes: dict[str, str] = {}

