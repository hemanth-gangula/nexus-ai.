"""Organization, membership and invitation management (Module 12).

Policy (enforced here, not in the UI):
- Only admins and owners manage people. Admins can manage viewers,
  analysts and other admins, and grant at most `admin`; only an owner can
  grant the owner role or change/remove an existing owner.
- An organization can never be left without an owner: the last owner can't
  be demoted, removed, or leave.
- Anyone can leave an organization themselves (except the last owner).
- Invitations are bound to one email address; the invite token is stored
  only as a SHA-256 hash and is single-use, revocable, and expires.
"""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.invitation import OrganizationInvitation
from app.models.membership import Membership, OrgRole
from app.models.organization import Organization
from app.models.user import User
from app.security.rbac import ROLE_RANK, role_at_least
from app.services.audit_service import AuditAction, AuditService, RequestMeta

INVITATION_TTL = timedelta(days=7)


class OrgServiceError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def hash_invite_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _as_utc(value: datetime) -> datetime:
    # SQLite (tests) returns naive datetimes even for timezone=True columns.
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def invitation_status(invitation: OrganizationInvitation, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    if invitation.accepted_at is not None:
        return "accepted"
    if invitation.revoked_at is not None:
        return "revoked"
    if _as_utc(invitation.expires_at) <= now:
        return "expired"
    return "pending"


def _can_manage(actor_role: OrgRole, target_role: OrgRole) -> bool:
    """Can someone with `actor_role` change or remove a member holding `target_role`?"""
    if actor_role == OrgRole.OWNER:
        return True
    return actor_role == OrgRole.ADMIN and ROLE_RANK[target_role] <= ROLE_RANK[OrgRole.ADMIN]


def _can_grant(actor_role: OrgRole, new_role: OrgRole) -> bool:
    if actor_role == OrgRole.OWNER:
        return True
    return actor_role == OrgRole.ADMIN and new_role != OrgRole.OWNER


class OrganizationService:
    def __init__(self, session: AsyncSession, meta: RequestMeta | None = None):
        self.session = session
        self.meta = meta
        self.audit = AuditService(session)

    # ---- organization ----------------------------------------------------

    async def get_organization(self, organization_id: uuid.UUID) -> Organization:
        org = await self.session.get(Organization, organization_id)
        if org is None:
            raise OrgServiceError(404, "Organization not found")
        return org

    async def rename(self, actor: User, organization_id: uuid.UUID, name: str) -> Organization:
        org = await self.get_organization(organization_id)
        old_name = org.name
        org.name = name
        self.audit.record(
            organization_id, AuditAction.ORG_UPDATED, actor, "organization", organization_id,
            {"old_name": old_name, "new_name": name}, self.meta,
        )
        await self.session.commit()
        return org

    # ---- members ---------------------------------------------------------

    async def list_members(self, organization_id: uuid.UUID) -> list[Membership]:
        result = await self.session.execute(
            select(Membership)
            .where(Membership.organization_id == organization_id)
            .options(selectinload(Membership.user))
            .order_by(Membership.created_at)
        )
        return list(result.scalars().all())

    async def _get_membership(self, organization_id: uuid.UUID, user_id: uuid.UUID) -> Membership:
        result = await self.session.execute(
            select(Membership)
            .where(Membership.organization_id == organization_id, Membership.user_id == user_id)
            .options(selectinload(Membership.user))
        )
        membership = result.scalar_one_or_none()
        if membership is None:
            raise OrgServiceError(404, "That user is not a member of this organization")
        return membership

    async def _owner_count(self, organization_id: uuid.UUID) -> int:
        return int(
            await self.session.scalar(
                select(func.count())
                .select_from(Membership)
                .where(Membership.organization_id == organization_id, Membership.role == OrgRole.OWNER)
            )
            or 0
        )

    async def change_role(
        self, actor: User, actor_membership: Membership, target_user_id: uuid.UUID, new_role: OrgRole
    ) -> Membership:
        org_id = actor_membership.organization_id
        target = await self._get_membership(org_id, target_user_id)
        if target.role == new_role:
            return target
        if not _can_manage(actor_membership.role, target.role):
            raise OrgServiceError(403, f"An {actor_membership.role.value} cannot change the role of an {target.role.value}")
        if not _can_grant(actor_membership.role, new_role):
            raise OrgServiceError(403, f"An {actor_membership.role.value} cannot grant the {new_role.value} role")
        if target.role == OrgRole.OWNER and await self._owner_count(org_id) <= 1:
            raise OrgServiceError(409, "The organization's last owner cannot be demoted - make someone else an owner first")

        old_role = target.role
        target.role = new_role
        self.audit.record(
            org_id, AuditAction.MEMBER_ROLE_CHANGED, actor, "user", target_user_id,
            {"email": target.user.email, "old_role": old_role.value, "new_role": new_role.value}, self.meta,
        )
        await self.session.commit()
        return target

    async def remove_member(self, actor: User, actor_membership: Membership, target_user_id: uuid.UUID) -> None:
        org_id = actor_membership.organization_id
        target = await self._get_membership(org_id, target_user_id)
        is_self = target_user_id == actor.id
        if not is_self and not _can_manage(actor_membership.role, target.role):
            raise OrgServiceError(403, f"An {actor_membership.role.value} cannot remove an {target.role.value}")
        if target.role == OrgRole.OWNER and await self._owner_count(org_id) <= 1:
            raise OrgServiceError(409, "The organization's last owner cannot be removed or leave")

        self.audit.record(
            org_id, AuditAction.MEMBER_LEFT if is_self else AuditAction.MEMBER_REMOVED, actor, "user", target_user_id,
            {"email": target.user.email, "role": target.role.value}, self.meta,
        )
        await self.session.delete(target)
        await self.session.commit()

    # ---- invitations -----------------------------------------------------

    async def list_invitations(self, organization_id: uuid.UUID) -> list[OrganizationInvitation]:
        result = await self.session.execute(
            select(OrganizationInvitation)
            .where(OrganizationInvitation.organization_id == organization_id)
            .order_by(OrganizationInvitation.created_at.desc())
        )
        return list(result.scalars().all())

    async def create_invitation(
        self, actor: User, actor_membership: Membership, email: str, role: OrgRole
    ) -> tuple[OrganizationInvitation, str]:
        """Returns the invitation and the raw token - the only time the raw
        token exists anywhere; only its hash is stored."""
        org_id = actor_membership.organization_id
        email = email.strip().lower()
        if not role_at_least(actor_membership.role, OrgRole.ADMIN):
            raise OrgServiceError(403, "Only admins and owners can invite people")
        if not _can_grant(actor_membership.role, role):
            raise OrgServiceError(403, f"An {actor_membership.role.value} cannot invite someone as {role.value}")

        existing_member = await self.session.scalar(
            select(Membership.id)
            .join(User, User.id == Membership.user_id)
            .where(Membership.organization_id == org_id, func.lower(User.email) == email)
        )
        if existing_member is not None:
            raise OrgServiceError(409, f"{email} is already a member of this organization")

        # Re-inviting the same email replaces any still-pending invitation, so
        # an admin can regenerate a lost link without leaving two live ones.
        now = datetime.now(UTC)
        for old in await self.list_invitations(org_id):
            if old.email == email and invitation_status(old, now) == "pending":
                old.revoked_at = now

        token = secrets.token_urlsafe(32)
        invitation = OrganizationInvitation(
            organization_id=org_id,
            email=email,
            role=role,
            token_hash=hash_invite_token(token),
            invited_by_user_id=actor.id,
            expires_at=now + INVITATION_TTL,
        )
        self.session.add(invitation)
        await self.session.flush()
        self.audit.record(
            org_id, AuditAction.INVITATION_CREATED, actor, "invitation", invitation.id,
            {"email": email, "role": role.value}, self.meta,
        )
        await self.session.commit()
        return invitation, token

    async def revoke_invitation(self, actor: User, organization_id: uuid.UUID, invitation_id: uuid.UUID) -> None:
        invitation = await self.session.get(OrganizationInvitation, invitation_id)
        if invitation is None or invitation.organization_id != organization_id:
            raise OrgServiceError(404, "Invitation not found")
        if invitation_status(invitation) != "pending":
            raise OrgServiceError(409, f"This invitation is already {invitation_status(invitation)}")
        invitation.revoked_at = datetime.now(UTC)
        self.audit.record(
            organization_id, AuditAction.INVITATION_REVOKED, actor, "invitation", invitation_id,
            {"email": invitation.email}, self.meta,
        )
        await self.session.commit()

    async def get_invitation_by_token(self, token: str) -> OrganizationInvitation:
        result = await self.session.execute(
            select(OrganizationInvitation)
            .where(OrganizationInvitation.token_hash == hash_invite_token(token))
            .options(selectinload(OrganizationInvitation.organization))
        )
        invitation = result.scalar_one_or_none()
        if invitation is None:
            raise OrgServiceError(404, "This invitation link is not valid")
        return invitation

    async def validate_invitation_for(self, token: str, email: str) -> OrganizationInvitation:
        invitation = await self.get_invitation_by_token(token)
        status = invitation_status(invitation)
        if status != "pending":
            raise OrgServiceError(410, f"This invitation has been {status}")
        if invitation.email != email.strip().lower():
            raise OrgServiceError(403, "This invitation was sent to a different email address")
        return invitation

    def join_via_invitation(self, invitation: OrganizationInvitation, user: User) -> Membership:
        """Adds the membership and marks the invitation used. Does not commit -
        the caller commits, so registration + joining are one transaction."""
        membership = Membership(user_id=user.id, organization_id=invitation.organization_id, role=invitation.role)
        self.session.add(membership)
        invitation.accepted_at = datetime.now(UTC)
        invitation.accepted_by_user_id = user.id
        self.audit.record(
            invitation.organization_id, AuditAction.MEMBER_JOINED, user, "user", user.id,
            {"email": user.email, "role": invitation.role.value, "invitation_id": str(invitation.id)}, self.meta,
        )
        if invitation.invited_by_user_id and invitation.invited_by_user_id != user.id:
            from app.models.notification import Notification

            self.session.add(
                Notification(
                    organization_id=invitation.organization_id,
                    user_id=invitation.invited_by_user_id,
                    kind="member.joined",
                    title=f"{user.full_name or user.email} joined your organization",
                    body=f"{user.email} accepted your invitation as {invitation.role.value}.",
                    link="/dashboard/team",
                )
            )
        return membership

    async def accept_invitation(self, user: User, token: str) -> Membership:
        invitation = await self.validate_invitation_for(token, user.email)
        if any(m.organization_id == invitation.organization_id for m in user.memberships):
            raise OrgServiceError(409, "You are already a member of this organization")
        membership = self.join_via_invitation(invitation, user)
        await self.session.commit()
        return membership
