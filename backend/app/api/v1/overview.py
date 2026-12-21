"""Dashboard Overview: workspace activity for any member of the organization."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.membership import OrgRole
from app.models.user import User
from app.security.rbac import require_org_role
from app.services.overview_service import OverviewService

router = APIRouter(prefix="/overview", tags=["overview"])


@router.get("/activity")
async def activity(
    organization_id: uuid.UUID,
    days: int = Query(7, ge=1, le=90),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    return await OverviewService(session).activity(organization_id, days, current_user.id)
