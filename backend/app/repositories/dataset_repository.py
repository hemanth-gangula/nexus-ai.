import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.dataset import Dataset, ImportRecord


class DatasetRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    def add(self, dataset: Dataset) -> None:
        self.session.add(dataset)

    def add_import_record(self, record: ImportRecord) -> None:
        self.session.add(record)

    async def get_by_id_for_org(self, dataset_id: uuid.UUID, organization_id: uuid.UUID) -> Dataset | None:
        stmt = (
            select(Dataset)
            .where(Dataset.id == dataset_id, Dataset.organization_id == organization_id)
            .options(selectinload(Dataset.columns))
        )
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_for_org(self, organization_id: uuid.UUID) -> list[Dataset]:
        stmt = (
            select(Dataset)
            .where(Dataset.organization_id == organization_id)
            .options(selectinload(Dataset.columns))
            .order_by(Dataset.created_at.desc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_import_record_for_org(self, record_id: uuid.UUID, organization_id: uuid.UUID) -> ImportRecord | None:
        stmt = select(ImportRecord).where(ImportRecord.id == record_id, ImportRecord.organization_id == organization_id)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def list_import_history_for_org(self, organization_id: uuid.UUID) -> list[ImportRecord]:
        stmt = (
            select(ImportRecord)
            .where(ImportRecord.organization_id == organization_id)
            .order_by(ImportRecord.created_at.desc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
