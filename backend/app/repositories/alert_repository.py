import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alert import AlertEvent, AlertEventStatus, AlertRule


class AlertRuleRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    def add(self, rule: AlertRule) -> None:
        self.session.add(rule)

    async def get_by_id_for_org(self, rule_id: uuid.UUID, organization_id: uuid.UUID) -> AlertRule | None:
        stmt = select(AlertRule).where(AlertRule.id == rule_id, AlertRule.organization_id == organization_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_for_org(self, organization_id: uuid.UUID, dataset_id: uuid.UUID | None = None) -> list[AlertRule]:
        stmt = select(AlertRule).where(AlertRule.organization_id == organization_id)
        if dataset_id is not None:
            stmt = stmt.where(AlertRule.dataset_id == dataset_id)
        stmt = stmt.order_by(AlertRule.created_at.desc())
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def delete(self, rule: AlertRule) -> None:
        await self.session.delete(rule)


class AlertEventRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    def add(self, event: AlertEvent) -> None:
        self.session.add(event)

    async def get_by_id_for_org(self, event_id: uuid.UUID, organization_id: uuid.UUID) -> AlertEvent | None:
        stmt = select(AlertEvent).where(AlertEvent.id == event_id, AlertEvent.organization_id == organization_id)
        result = await self.session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_for_org(
        self,
        organization_id: uuid.UUID,
        status: AlertEventStatus | None = None,
        alert_rule_id: uuid.UUID | None = None,
    ) -> list[AlertEvent]:
        stmt = select(AlertEvent).where(AlertEvent.organization_id == organization_id)
        if status is not None:
            stmt = stmt.where(AlertEvent.status == status)
        if alert_rule_id is not None:
            stmt = stmt.where(AlertEvent.alert_rule_id == alert_rule_id)
        stmt = stmt.order_by(AlertEvent.created_at.desc())
        result = await self.session.execute(stmt)
        return list(result.scalars().all())
