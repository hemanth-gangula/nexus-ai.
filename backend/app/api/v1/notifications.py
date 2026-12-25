"""The signed-in user's own in-app notifications, per organization."""

import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session_user
from app.core.database import get_db
from app.models.membership import OrgRole
from app.models.user import User
from app.schemas.notification import MarkReadRequest, NotificationListOut, NotificationOut
from app.security.rbac import require_org_role
from app.services.notification_service import NotificationService

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("", response_model=NotificationListOut)
async def list_notifications(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_session_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    items, unread = await NotificationService(session).list_for_user(organization_id, current_user.id)
    return NotificationListOut(items=[NotificationOut.model_validate(n) for n in items], unread=unread)


@router.post("/read", status_code=status.HTTP_204_NO_CONTENT)
async def mark_read(
    organization_id: uuid.UUID,
    body: MarkReadRequest,
    current_user: User = Depends(get_session_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    await NotificationService(session).mark_read(organization_id, current_user.id, body.ids)
