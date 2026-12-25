import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.workflow import WorkflowExecution


class WorkflowRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_for_org(self, execution_id: uuid.UUID, organization_id: uuid.UUID) -> WorkflowExecution | None:
        result = await self.session.execute(
            select(WorkflowExecution).where(
                WorkflowExecution.id == execution_id, WorkflowExecution.organization_id == organization_id
            )
        )
        return result.scalar_one_or_none()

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
