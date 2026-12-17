import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.ingestion.file_storage import save_upload
from app.models.document import DocumentChunk, DocumentStatus, RagDocument
from app.rag.chunking import chunk_pages
from app.rag.context_assembly import extract_citations
from app.rag.embeddings import embed_query, embed_texts
from app.rag.reranker import rerank
from app.rag.retrieval import hybrid_search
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

            document.storage_path = save_upload(organization_id, document.id, filename, raw_bytes)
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
    ) -> dict:
        all_chunks = await self.documents.list_chunks_for_org(organization_id, document_ids)
        if not all_chunks:
            return {"query": query, "results": [], "citations": [], "reranked": False}

        document_name_by_id = {}
        chunk_dicts = []
        for chunk in all_chunks:
            if chunk.document_id not in document_name_by_id:
                doc = await self.documents.get_by_id_for_org(chunk.document_id, organization_id)
                document_name_by_id[chunk.document_id] = doc.filename if doc else "unknown"
            chunk_dicts.append(
                {
                    "document_id": str(chunk.document_id),
                    "document_name": document_name_by_id[chunk.document_id],
                    "chunk_index": chunk.chunk_index,
                    "page_number": chunk.page_number,
                    "text": chunk.text,
                    "embedding": chunk.embedding,
                }
            )

        query_embedding = embed_query(query)
        ranked = hybrid_search(query, query_embedding, chunk_dicts)

        # Retrieve a wider candidate pool than top_k, then rerank with the
        # (slower but more accurate) cross-encoder before truncating - this
        # is what "reranking" means here, not a cosmetic second pass.
        candidate_pool = ranked[: max(top_k * 4, 10)]
        reranked = use_reranker and len(candidate_pool) > 1
        if reranked:
            scores = rerank(query, [c["text"] for c in candidate_pool])
            for chunk, score in zip(candidate_pool, scores):
                chunk["rerank_score"] = score
            candidate_pool.sort(key=lambda c: c["rerank_score"], reverse=True)

        top_results = candidate_pool[:top_k]
        return {
            "query": query,
            "results": top_results,
            "citations": extract_citations(top_results),
            "reranked": reranked,
        }
