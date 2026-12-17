import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.document import DocumentChunk, RagDocument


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

    async def list_chunks_for_org(
        self, organization_id: uuid.UUID, document_ids: list[uuid.UUID] | None = None
    ) -> list[DocumentChunk]:
        stmt = select(DocumentChunk).where(DocumentChunk.organization_id == organization_id)
        if document_ids:
            stmt = stmt.where(DocumentChunk.document_id.in_(document_ids))
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def delete(self, document: RagDocument) -> None:
        await self.session.delete(document)
