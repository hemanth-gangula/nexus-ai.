"""Organization API keys: admins create and revoke them for n8n and scripts.

Managing keys needs a signed-in admin; a key can't create or list keys.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session_user
from app.core.database import get_db
from app.models.membership import OrgRole
from app.models.user import User
from app.schemas.api_key import ApiKeyCreatedOut, ApiKeyCreateRequest, ApiKeyOut
from app.security.rbac import require_org_role
from app.services.api_key_service import ApiKeyError, ApiKeyService
from app.services.audit_service import RequestMeta, get_request_meta

router = APIRouter(prefix="/organizations/{organization_id}/api-keys", tags=["api-keys"])


@router.get("", response_model=list[ApiKeyOut])
async def list_api_keys(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_session_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    return await ApiKeyService(session).list(organization_id)


@router.post("", response_model=ApiKeyCreatedOut, status_code=status.HTTP_201_CREATED)
async def create_api_key(
    organization_id: uuid.UUID,
    data: ApiKeyCreateRequest,
    current_user: User = Depends(get_session_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    try:
        created = await ApiKeyService(session, meta).create(
            current_user, organization_id, data.name, OrgRole(data.role), data.expires_in_days
        )
    except ApiKeyError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return ApiKeyCreatedOut(**ApiKeyOut.model_validate(created.key).model_dump(), secret=created.secret)


@router.delete("/{key_id}", response_model=ApiKeyOut)
async def revoke_api_key(
    organization_id: uuid.UUID,
    key_id: uuid.UUID,
    current_user: User = Depends(get_session_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    try:
        return await ApiKeyService(session, meta).revoke(current_user, organization_id, key_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
