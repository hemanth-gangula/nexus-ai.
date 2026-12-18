import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.workflow import WorkflowExecution


class WorkflowRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    def add(self, execution: WorkflowExecution) -> None:
        self.session.add(execution)

    async def list_for_org(self, organization_id: uuid.UUID) -> list[WorkflowExecution]:
        stmt = (
            select(WorkflowExecution)
            .where(WorkflowExecution.organization_id == organization_id)
            .order_by(WorkflowExecution.created_at.desc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
