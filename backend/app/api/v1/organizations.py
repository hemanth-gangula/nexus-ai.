import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.alerts import slack
from app.api.deps import get_session_user
from app.core.database import get_db
from app.models.ai_observability import AIInteraction
from app.models.alert import AlertRule
from app.models.invitation import OrganizationInvitation
from app.models.membership import OrgRole
from app.models.organization import Organization
from app.models.user import User
from app.repositories.audit_repository import AuditRepository
from app.retention.purge import RETENTION_CHOICES, purge_organization
from app.schemas.organizations import (
    AIRetentionOut,
    AIRetentionPurgeOut,
    AIRetentionUpdate,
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
    SlackSettingsOut,
    SlackSettingsUpdate,
    SlackTestOut,
)
from app.security.rbac import require_org_role
from app.security.secret_box import encrypt
from app.services.audit_service import AuditAction, AuditService, RequestMeta, get_request_meta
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
    current_user: User = Depends(get_session_user),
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
    current_user: User = Depends(get_session_user),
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


async def _retention_out(session: AsyncSession, org: Organization) -> AIRetentionOut:
    pending = 0
    if org.ai_retention_days:
        cutoff = datetime.now(UTC) - timedelta(days=org.ai_retention_days)
        pending = await session.scalar(
            select(func.count())
            .select_from(AIInteraction)
            .where(
                AIInteraction.organization_id == org.id,
                AIInteraction.created_at < cutoff,
                AIInteraction.content_purged_at.is_(None),
            )
        ) or 0
    return AIRetentionOut(
        retention_days=org.ai_retention_days,
        choices=list(RETENTION_CHOICES),
        last_run_at=org.ai_retention_last_run_at,
        pending_interactions=pending,
    )


@router.get("/{organization_id}/ai-retention", response_model=AIRetentionOut)
async def get_ai_retention(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_session_user),
    session: AsyncSession = Depends(get_db),
):
    require_org_role(current_user, organization_id, OrgRole.VIEWER)
    return await _retention_out(session, await session.get(Organization, organization_id))


@router.put("/{organization_id}/ai-retention", response_model=AIRetentionOut)
async def set_ai_retention(
    organization_id: uuid.UUID,
    body: AIRetentionUpdate,
    current_user: User = Depends(get_session_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    """Sets how long AI questions, answers and chats are kept. Older content
    is removed by the hourly job, or right away with the purge endpoint."""
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    org = await session.get(Organization, organization_id)
    previous = org.ai_retention_days
    org.ai_retention_days = body.retention_days
    await session.commit()
    if previous != body.retention_days:
        await AuditService(session).record_and_commit(
            organization_id, AuditAction.AI_RETENTION_CHANGED, current_user, "organization", organization_id,
            {"from_days": previous, "to_days": body.retention_days}, meta,
        )
    return await _retention_out(session, org)


@router.post("/{organization_id}/ai-retention/purge", response_model=AIRetentionPurgeOut)
async def purge_ai_data(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_session_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    """Applies the retention policy now instead of waiting for the hourly job."""
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    org = await session.get(Organization, organization_id)
    if not org.ai_retention_days:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Choose a retention period first.")
    counts = await purge_organization(session, org)
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.AI_DATA_PURGED, current_user, "organization", organization_id,
        {**counts, "retention_days": org.ai_retention_days}, meta,
    )
    return AIRetentionPurgeOut(**counts)


async def _slack_out(session: AsyncSession, org: Organization) -> SlackSettingsOut:
    url, problem = await slack.organization_webhook(session, org.id)
    rules = await session.scalar(
        select(func.count()).select_from(AlertRule).where(
            AlertRule.organization_id == org.id, AlertRule.notify_slack.is_(True)
        )
    ) or 0
    return SlackSettingsOut(
        connected=org.slack_webhook_encrypted is not None,
        webhook_hint=slack.webhook_hint(url) if url else None,
        channel_label=org.slack_channel_label,
        connected_at=org.slack_connected_at,
        problem=problem,
        rules_with_slack=rules,
    )


@router.get("/{organization_id}/slack", response_model=SlackSettingsOut)
async def get_slack_settings(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_session_user),
    session: AsyncSession = Depends(get_db),
):
    # Analysts see whether Slack is connected (to switch it on for a rule), not the webhook.
    require_org_role(current_user, organization_id, OrgRole.ANALYST)
    return await _slack_out(session, await session.get(Organization, organization_id))


@router.put("/{organization_id}/slack", response_model=SlackSettingsOut)
async def connect_slack(
    organization_id: uuid.UUID,
    body: SlackSettingsUpdate,
    current_user: User = Depends(get_session_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    """Saves the organization's Slack incoming webhook (encrypted)."""
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    try:
        url = slack.validate_webhook_url(body.webhook_url)
    except slack.InvalidWebhookError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    org = await session.get(Organization, organization_id)
    org.slack_webhook_encrypted = encrypt(url)
    org.slack_channel_label = (body.channel_label or "").strip().lstrip("#") or None
    org.slack_connected_at = datetime.now(UTC)
    await session.commit()
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.SLACK_CONNECTED, current_user, "organization", organization_id,
        {"channel": org.slack_channel_label, "webhook": slack.webhook_hint(url)}, meta,
    )
    return await _slack_out(session, org)


@router.delete("/{organization_id}/slack", status_code=status.HTTP_204_NO_CONTENT)
async def disconnect_slack(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_session_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    org = await session.get(Organization, organization_id)
    if org.slack_webhook_encrypted is None:
        return
    org.slack_webhook_encrypted = None
    org.slack_channel_label = None
    org.slack_connected_at = None
    await session.commit()
    await AuditService(session).record_and_commit(
        organization_id, AuditAction.SLACK_DISCONNECTED, current_user, "organization", organization_id, {}, meta,
    )


@router.post("/{organization_id}/slack/test", response_model=SlackTestOut)
async def test_slack(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_session_user),
    session: AsyncSession = Depends(get_db),
):
    """Posts a test message to the connected channel."""
    require_org_role(current_user, organization_id, OrgRole.ADMIN)
    url, problem = await slack.organization_webhook(session, organization_id)
    if url is None:
        return SlackTestOut(ok=False, error=problem or "Connect Slack first.")
    org = await session.get(Organization, organization_id)
    result = await slack.get_slack_sender().post(url, slack.test_payload(org.name))
    return SlackTestOut(ok=result.ok, error=result.error)


@router.get("/{organization_id}/members", response_model=list[MemberOut])
async def list_members(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_session_user),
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
    current_user: User = Depends(get_session_user),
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
    current_user: User = Depends(get_session_user),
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
    current_user: User = Depends(get_session_user),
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
    current_user: User = Depends(get_session_user),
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
    current_user: User = Depends(get_session_user),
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
    current_user: User = Depends(get_session_user),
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
    current_user: User = Depends(get_session_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    try:
        membership = await OrganizationService(session, meta).accept_invitation(current_user, body.token)
    except OrgServiceError as exc:
        raise _http(exc) from exc
    return {"organization_id": str(membership.organization_id), "role": membership.role.value}
