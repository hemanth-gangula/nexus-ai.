"""Creating and reading in-app notifications."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.membership import Membership, OrgRole
from app.models.notification import Notification
from app.security.rbac import role_at_least

LIST_LIMIT = 30


class NotificationService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def notify_members(
        self,
        organization_id: uuid.UUID,
        *,
        kind: str,
        title: str,
        body: str = "",
        link: str | None = None,
        min_role: OrgRole = OrgRole.VIEWER,
        exclude_user_id: uuid.UUID | None = None,
    ) -> int:
        """Adds one notification per member with at least `min_role`. Does not commit."""
        result = await self.session.execute(select(Membership).where(Membership.organization_id == organization_id))
        count = 0
        for membership in result.scalars().all():
            if membership.user_id == exclude_user_id or not role_at_least(membership.role, min_role):
                continue
            self.session.add(
                Notification(
                    organization_id=organization_id,
                    user_id=membership.user_id,
                    kind=kind,
                    title=title[:255],
                    body=body,
                    link=link,
                )
            )
            count += 1
        return count

    def notify_user(
        self, organization_id: uuid.UUID, user_id: uuid.UUID, *, kind: str, title: str, body: str = "", link: str | None = None
    ) -> None:
        """Adds one notification for one person. Does not commit."""
        self.session.add(
            Notification(organization_id=organization_id, user_id=user_id, kind=kind, title=title[:255], body=body, link=link)
        )

    async def list_for_user(self, organization_id: uuid.UUID, user_id: uuid.UUID) -> tuple[list[Notification], int]:
        own = (Notification.organization_id == organization_id, Notification.user_id == user_id)
        items = (
            await self.session.execute(
                select(Notification).where(*own).order_by(Notification.created_at.desc()).limit(LIST_LIMIT)
            )
        ).scalars().all()
        unread = (
            await self.session.execute(select(func.count()).select_from(Notification).where(*own, Notification.read_at.is_(None)))
        ).scalar_one()
        return list(items), unread

    async def mark_read(self, organization_id: uuid.UUID, user_id: uuid.UUID, ids: list[uuid.UUID] | None) -> None:
        """Marks the given notifications (or all of them, when `ids` is None) as read."""
        statement = update(Notification).where(
            Notification.organization_id == organization_id,
            Notification.user_id == user_id,
            Notification.read_at.is_(None),
        )
        if ids is not None:
            statement = statement.where(Notification.id.in_(ids))
        await self.session.execute(statement.values(read_at=datetime.now(UTC)))
        await self.session.commit()
