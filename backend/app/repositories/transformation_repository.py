import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import TransformationHistory


class TransformationRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    def add(self, record: TransformationHistory) -> None:
        self.session.add(record)

    async def list_for_dataset(self, dataset_id: uuid.UUID, organization_id: uuid.UUID) -> list[TransformationHistory]:
        stmt = (
            select(TransformationHistory)
            .where(
                TransformationHistory.source_dataset_id == dataset_id,
                TransformationHistory.organization_id == organization_id,
            )
            .order_by(TransformationHistory.created_at.desc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
