import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.report import Report


class ReportRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    def add(self, report: Report) -> None:
        self.session.add(report)

    async def get_by_id_for_org(self, report_id: uuid.UUID, organization_id: uuid.UUID) -> Report | None:
        stmt = select(Report).where(Report.id == report_id, Report.organization_id == organization_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_for_org(self, organization_id: uuid.UUID) -> list[Report]:
        stmt = select(Report).where(Report.organization_id == organization_id).order_by(Report.created_at.desc())
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
