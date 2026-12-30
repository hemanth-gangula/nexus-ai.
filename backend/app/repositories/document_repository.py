import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import Float, bindparam, func, literal_column, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.document import DocumentChunk, RagDocument
from app.models.types import EMBEDDING_DIMENSIONS


class DocumentRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    def add(self, document: RagDocument) -> None:
        self.session.add(document)

    def add_chunk(self, chunk: DocumentChunk) -> None:
        self.session.add(chunk)

    async def get_by_id_for_org(self, document_id: uuid.UUID, organization_id: uuid.UUID) -> RagDocument | None:
        stmt = (
            select(RagDocument)
            .where(RagDocument.id == document_id, RagDocument.organization_id == organization_id)
            .options(selectinload(RagDocument.chunks))
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_for_org(self, organization_id: uuid.UUID) -> list[RagDocument]:
        stmt = (
            select(RagDocument)
            .where(RagDocument.organization_id == organization_id)
            .order_by(RagDocument.created_at.desc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def chunks_with_names(
        self, organization_id: uuid.UUID, document_ids: list[uuid.UUID] | None = None
    ) -> list[tuple[DocumentChunk, str]]:
        """Every chunk of the organization (optionally of some documents), with its document's filename."""
        stmt = (
            select(DocumentChunk, RagDocument.filename)
            .join(RagDocument, RagDocument.id == DocumentChunk.document_id)
            .where(DocumentChunk.organization_id == organization_id)
        )
        if document_ids:
            stmt = stmt.where(DocumentChunk.document_id.in_(document_ids))
        return [(chunk, name) for chunk, name in (await self.session.execute(stmt)).all()]

    async def candidate_chunks(
        self,
        organization_id: uuid.UUID,
        document_ids: list[uuid.UUID] | None,
        query_embedding: list[float],
        query_terms: list[str],
        nearest: int,
    ) -> list[tuple[DocumentChunk, str]]:
        """Postgres only. The chunks worth ranking for a query: the `nearest`
        by cosine distance (pgvector HNSW index), plus every chunk sharing a
        word with the query (full-text index). Any chunk outside both sets
        has no keyword overlap and a lower similarity than all `nearest`
        ones, so it can't outrank them in hybrid search."""
        # The HNSW index is shared by all organizations. An iterative scan keeps
        # reading it until `nearest` rows of *this* organization are found,
        # rather than stopping after ef_search rows overall (pgvector >= 0.8).
        await self.session.execute(text("SET LOCAL hnsw.iterative_scan = relaxed_order"))
        await self.session.execute(text(f"SET LOCAL hnsw.ef_search = {max(40, int(nearest))}"))

        scope = [DocumentChunk.organization_id == organization_id]
        if document_ids:
            scope.append(DocumentChunk.document_id.in_(document_ids))
        qvec = bindparam("query_embedding", query_embedding, type_=Vector(EMBEDDING_DIMENSIONS))
        nearest_ids = (
            select(DocumentChunk.id)
            .where(*scope)
            .order_by(DocumentChunk.embedding.op("<=>", return_type=Float)(qvec))
            .limit(nearest)
        )
        match = DocumentChunk.id.in_(nearest_ids)
        if query_terms:
            # Same expression as the GIN index, so the index is used.
            # Terms are [a-z0-9]+ (app/rag/retrieval.py), so they are safe tsquery input.
            simple = literal_column("'simple'::regconfig")
            tsvector = func.to_tsvector(simple, DocumentChunk.text)
            tsquery = func.to_tsquery(simple, " | ".join(query_terms))
            match = or_(match, tsvector.op("@@")(tsquery))
        stmt = (
            select(DocumentChunk, RagDocument.filename)
            .join(RagDocument, RagDocument.id == DocumentChunk.document_id)
            .where(*scope, match)
        )
        return [(chunk, name) for chunk, name in (await self.session.execute(stmt)).all()]

    async def delete(self, document: RagDocument) -> None:
        from app.ingestion.file_storage import forget_copies

        await forget_copies(self.session, [document.storage_path])
        await self.session.delete(document)
