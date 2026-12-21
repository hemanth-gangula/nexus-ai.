import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog


def _escape_like(value: str) -> str:
    # "_" is a LIKE wildcard and appears in real action names (alert_rule.*).
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class AuditRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    def _filtered(self, organization_id: uuid.UUID, action_prefix: str | None):
        stmt = select(AuditLog).where(AuditLog.organization_id == organization_id)
        if action_prefix:
            # "member" matches member.joined/member.role_changed/...; an exact
            # action name matches only itself.
            stmt = stmt.where(
                (AuditLog.action == action_prefix)
                | AuditLog.action.like(f"{_escape_like(action_prefix)}.%", escape="\\")
            )
        return stmt

    async def list_for_org(
        self, organization_id: uuid.UUID, action_prefix: str | None = None, limit: int = 50, offset: int = 0
    ) -> tuple[list[AuditLog], int]:
        base = self._filtered(organization_id, action_prefix)
        total = await self.session.scalar(select(func.count()).select_from(base.subquery()))
        rows = await self.session.execute(
            base.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit).offset(offset)
        )
        return list(rows.scalars().all()), int(total or 0)
