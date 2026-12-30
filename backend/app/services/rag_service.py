import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.ingestion.file_storage import store_upload
from app.models.document import DocumentChunk, DocumentStatus, RagDocument
from app.rag.chunking import chunk_pages
from app.rag.context_assembly import extract_citations
from app.rag.embeddings import embed_query, embed_texts
from app.rag.reranker import rerank
from app.rag.evaluation import rank
from app.rag.multi_document import missing_documents, select_excerpts
from app.rag.retrieval import hybrid_search, query_terms
from app.rag.text_extraction import DocumentParseError, UnsupportedDocumentTypeError, extract_pages
from app.repositories.document_repository import DocumentRepository


class RagService:
    def __init__(self, session: AsyncSession):
        self.session = session
        self.documents = DocumentRepository(session)

    async def ingest_document(
        self,
        organization_id: uuid.UUID,
        uploaded_by_user_id: uuid.UUID,
        filename: str,
        raw_bytes: bytes,
        chunk_size: int = 800,
        chunk_overlap: int = 120,
    ) -> RagDocument:
        document = RagDocument(
            organization_id=organization_id,
            uploaded_by_user_id=uploaded_by_user_id,
            filename=filename,
            storage_path="",
            status=DocumentStatus.PROCESSING,
        )
        self.documents.add(document)
        await self.session.flush()

        try:
            pages = extract_pages(filename, raw_bytes)
            chunks = chunk_pages(pages, chunk_size=chunk_size, overlap=chunk_overlap)
            if not chunks:
                raise DocumentParseError("No chunkable text extracted from this document")

            embeddings = embed_texts([c["text"] for c in chunks])

            document.storage_path = await store_upload(self.session, organization_id, document.id, filename, raw_bytes)
            for chunk, embedding in zip(chunks, embeddings):
                self.documents.add_chunk(
                    DocumentChunk(
                        document_id=document.id,
                        organization_id=organization_id,
                        chunk_index=chunk["chunk_index"],
                        page_number=chunk["page_number"],
                        text=chunk["text"],
                        embedding=embedding,
                    )
                )
            document.status = DocumentStatus.READY
            document.chunk_count = len(chunks)
        except (UnsupportedDocumentTypeError, DocumentParseError) as exc:
            document.status = DocumentStatus.FAILED
            document.error_message = str(exc)

        await self.session.commit()
        await self.session.refresh(document, attribute_names=["chunks"])
        return document

    async def search(
        self,
        organization_id: uuid.UUID,
        query: str,
        document_ids: list[uuid.UUID] | None = None,
        top_k: int = 5,
        use_reranker: bool = True,
        balance_documents: bool = False,
    ) -> dict:
        """The top_k passages for a query. With balance_documents (used for
        answers), every relevant document keeps at least its best passage
        instead of one document taking every slot, and with two or more
        document_ids each chosen document is represented
        (app/rag/multi_document.py). Without it, plain top_k: what /search
        returns and the retrieval evaluation measures."""
        query_embedding = embed_query(query)
        chunk_dicts = await self.chunk_dicts(organization_id, document_ids, query, query_embedding, top_k)
        if not chunk_dicts:
            return {"query": query, "results": [], "citations": [], "reranked": False}

        # A wider candidate pool than top_k is reranked with the (slower but
        # more accurate) cross-encoder before truncating - this is what
        # "reranking" means here, not a cosmetic second pass. The same steps
        # are what the retrieval evaluation measures (app/rag/evaluation.py).
        mode = "hybrid_rerank" if use_reranker else "hybrid"
        candidate_pool = rank(mode, query, query_embedding, chunk_dicts, top_k, rerank)
        reranked = use_reranker and len(candidate_pool) > 1

        if balance_documents:
            required = {str(d) for d in document_ids} if document_ids and len(document_ids) > 1 else set()
            candidate_pool = self._add_missing_documents(
                query, query_embedding, chunk_dicts, candidate_pool, required, reranked
            )
            top_results = select_excerpts(candidate_pool, top_k, required)
        else:
            top_results = candidate_pool[:top_k]
        return {
            "query": query,
            "results": top_results,
            "citations": extract_citations(top_results),
            "reranked": reranked,
        }

    @staticmethod
    def _add_missing_documents(
        query: str,
        query_embedding: list[float],
        chunk_dicts: list[dict],
        pool: list[dict],
        required: set[str],
        reranked: bool,
    ) -> list[dict]:
        """A chosen document can miss the candidate pool when another one
        has many close passages; add its best passage, scored like the rest."""
        missing = missing_documents(pool, required)
        if not missing:
            return pool
        extras: list[dict] = []
        seen: set[str] = set()
        for chunk in hybrid_search(query, query_embedding, [c for c in chunk_dicts if c["document_id"] in missing]):
            if chunk["document_id"] not in seen:
                seen.add(chunk["document_id"])
                extras.append(chunk)
        if not extras:
            return pool
        if reranked:
            for chunk, score in zip(extras, rerank(query, [c["text"] for c in extras])):
                chunk["rerank_score"] = score
            return sorted(pool + extras, key=lambda c: c["rerank_score"], reverse=True)
        return pool + extras

    async def chunk_dicts(
        self,
        organization_id: uuid.UUID,
        document_ids: list[uuid.UUID] | None = None,
        query: str | None = None,
        query_embedding: list[float] | None = None,
        top_k: int = 5,
    ) -> list[dict]:
        """Chunks to rank. Given a query on Postgres, only the candidates the
        database picks with pgvector and full-text search; otherwise (no
        query, or the SQLite test database) every chunk."""
        if query is not None and query_embedding is not None and self._uses_pgvector():
            rows = await self.documents.candidate_chunks(
                organization_id, document_ids, query_embedding, sorted(query_terms(query)), max(100, top_k * 10)
            )
        else:
            rows = await self.documents.chunks_with_names(organization_id, document_ids)
        return [
            {
                "document_id": str(chunk.document_id),
                "document_name": name,
                "chunk_index": chunk.chunk_index,
                "page_number": chunk.page_number,
                "text": chunk.text,
                "embedding": chunk.embedding,
            }
            for chunk, name in rows
        ]

    def _uses_pgvector(self) -> bool:
        return self.session.bind.dialect.name == "postgresql"

