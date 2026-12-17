import uuid
from datetime import datetime

from pydantic import BaseModel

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
