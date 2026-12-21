import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.invitation import OrganizationInvitation
from app.models.membership import OrgRole
from app.models.user import User
from app.repositories.audit_repository import AuditRepository
from app.schemas.organizations import (
    AuditLogOut,
    AuditLogPageOut,
    InvitationAcceptRequest,
    InvitationCreatedOut,
    InvitationCreateRequest,
    InvitationOut,
    InvitationPreviewOut,
    MemberOut,
    MemberRoleUpdateRequest,
    OrganizationOut,
    OrganizationUpdateRequest,
)
from app.security.rbac import require_org_role
from app.services.audit_service import RequestMeta, get_request_meta
from app.services.organization_service import OrganizationService, OrgServiceError, invitation_status

router = APIRouter(prefix="/organizations", tags=["organizations"])
invitations_router = APIRouter(prefix="/invitations", tags=["organizations"])


def _http(exc: OrgServiceError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


def _invitation_out(inv: OrganizationInvitation) -> InvitationOut:
    return InvitationOut(
        id=inv.id, email=inv.email, role=inv.role, status=invitation_status(inv),
        expires_at=inv.expires_at, created_at=inv.created_at,
    )


@router.get("/{organization_id}", response_model=OrganizationOut)
async def get_organization(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    membership = require_org_role(current_user, organization_id, OrgRole.VIEWER)
    service = OrganizationService(session)
    org = await service.get_organization(organization_id)
    members = await service.list_members(organization_id)
    return OrganizationOut(
        id=org.id, name=org.name, slug=org.slug, created_at=org.created_at,
        my_role=membership.role, member_count=len(members),
    )


@router.patch("/{organization_id}", response_model=OrganizationOut)
async def update_organization(
    organization_id: uuid.UUID,
    body: OrganizationUpdateRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    membership = require_org_role(current_user, organization_id, OrgRole.ADMIN)
    service = OrganizationService(session, meta)
    org = await service.rename(current_user, organization_id, body.name)
    members = await service.list_members(organization_id)
    return OrganizationOut(
        id=org.id, name=org.name, slug=org.slug, created_at=org.created_at,
        my_role=membership.role, member_count=len(members),
    )


@router.get("/{organization_id}/members", response_model=list[MemberOut])
async def list_members(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    members = await OrganizationService(session).list_members(organization_id)
    return [
        MemberOut(
            user_id=m.user_id, email=m.user.email, full_name=m.user.full_name, role=m.role,
            is_active=m.user.is_active, joined_at=m.created_at,
        )
        for m in members
    ]


@router.patch("/{organization_id}/members/{user_id}", response_model=MemberOut)
async def update_member_role(
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    body: MemberRoleUpdateRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    actor_membership = require_org_role(current_user, organization_id, OrgRole.ADMIN)
    try:
        m = await OrganizationService(session, meta).change_role(current_user, actor_membership, user_id, body.role)
    except OrgServiceError as exc:
        raise _http(exc) from exc
    return MemberOut(
        user_id=m.user_id, email=m.user.email, full_name=m.user.full_name, role=m.role,
        is_active=m.user.is_active, joined_at=m.created_at,
    )


@router.delete("/{organization_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_member(
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    # Anyone may remove themselves (leave); removing others needs admin.
    minimum = OrgRole.VIEWER if user_id == current_user.id else OrgRole.ADMIN
    actor_membership = require_org_role(current_user, organization_id, minimum)
    try:
        await OrganizationService(session, meta).remove_member(current_user, actor_membership, user_id)
    except OrgServiceError as exc:
        raise _http(exc) from exc


@router.get("/{organization_id}/invitations", response_model=list[InvitationOut])
async def list_invitations(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    invitations = await OrganizationService(session).list_invitations(organization_id)
    return [_invitation_out(i) for i in invitations]


@router.post(
    "/{organization_id}/invitations", response_model=InvitationCreatedOut, status_code=status.HTTP_201_CREATED
)
async def create_invitation(
    organization_id: uuid.UUID,
    body: InvitationCreateRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    actor_membership = require_org_role(current_user, organization_id, OrgRole.ADMIN)
    try:
        inv, token = await OrganizationService(session, meta).create_invitation(
            current_user, actor_membership, body.email, body.role
        )
    except OrgServiceError as exc:
        raise _http(exc) from exc
    return InvitationCreatedOut(**_invitation_out(inv).model_dump(), token=token)


@router.delete("/{organization_id}/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invitation(
    organization_id: uuid.UUID,
    invitation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    try:
        await OrganizationService(session, meta).revoke_invitation(current_user, organization_id, invitation_id)
    except OrgServiceError as exc:
        raise _http(exc) from exc


@router.get("/{organization_id}/audit-logs", response_model=AuditLogPageOut)
async def list_audit_logs(
    organization_id: uuid.UUID,
    action: str | None = Query(None, max_length=100, description="Exact action, or a prefix like 'member'"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    items, total = await AuditRepository(session).list_for_org(organization_id, action, limit, offset)
    return AuditLogPageOut(
        items=[AuditLogOut.model_validate(i) for i in items], total=total, limit=limit, offset=offset
    )


# ---- invitee side (not scoped to an org the caller already belongs to) ----


@invitations_router.get("/{token}", response_model=InvitationPreviewOut)
async def preview_invitation(token: str, session: AsyncSession = Depends(get_db)):
    """Unauthenticated on purpose: someone opening an invite link may not
    have an account yet. Possessing the token is what authorizes seeing
    which org/email/role it is for - nothing else is exposed."""
    try:
        inv = await OrganizationService(session).get_invitation_by_token(token)
    except OrgServiceError as exc:
        raise _http(exc) from exc
    return InvitationPreviewOut(
        organization_name=inv.organization.name, email=inv.email, role=inv.role,
        status=invitation_status(inv), expires_at=inv.expires_at,
    )


@invitations_router.post("/accept", status_code=status.HTTP_201_CREATED)
async def accept_invitation(
    body: InvitationAcceptRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    try:
        membership = await OrganizationService(session, meta).accept_invitation(current_user, body.token)
    except OrgServiceError as exc:
        raise _http(exc) from exc
    return {"organization_id": str(membership.organization_id), "role": membership.role.value}
