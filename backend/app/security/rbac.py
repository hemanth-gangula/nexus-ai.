"""Role-based access control for organization-scoped endpoints.

Roles are strictly hierarchical: viewer < analyst < admin < owner. Every
tenant-scoped endpoint calls `require_org_role` with the *minimum* role its
action needs, which both enforces tenant isolation (403 if the user is not
a member of the organization at all) and the role check in one place.

What each role is for:
- viewer:  read and ask - list/view data, compute analytics/ML, ETL
           previews, document search, AI/agent questions. Nothing persisted.
- analyst: create and change the org's data - uploads, ETL apply, reports,
           alert rules, documents, workflow trigger *requests* (pending).
- admin:   people and external side effects - approved automation
           triggers, member/invitation management, audit log.
- owner:   everything, plus granting/removing the owner role.
"""

import uuid
from dataclasses import dataclass

from fastapi import HTTPException, status

from app.models.membership import Membership, OrgRole
from app.models.user import User

ROLE_RANK: dict[OrgRole, int] = {
    OrgRole.VIEWER: 0,
    OrgRole.ANALYST: 1,
    OrgRole.ADMIN: 2,
    OrgRole.OWNER: 3,
}


def role_at_least(role: OrgRole, minimum: OrgRole) -> bool:
    return ROLE_RANK[role] >= ROLE_RANK[minimum]


@dataclass(frozen=True)
class EffectiveMembership:
    """What an API key may do: the creator's membership, capped at the key's role."""

    user_id: uuid.UUID
    organization_id: uuid.UUID
    role: OrgRole


def get_membership(user: User, organization_id: uuid.UUID) -> Membership | EffectiveMembership | None:
    membership = next((m for m in user.memberships if m.organization_id == organization_id), None)
    scope = user.api_key_scope
    if scope is None or membership is None:
        return membership
    # An API key reaches only its own organization, and never more than both
    # its own role and its creator's current role allow.
    if organization_id != scope.organization_id:
        return None
    role = min(membership.role, scope.role, key=lambda r: ROLE_RANK[r])
    return EffectiveMembership(user_id=user.id, organization_id=organization_id, role=role)


def require_org_role(
    user: User, organization_id: uuid.UUID, minimum: OrgRole = OrgRole.VIEWER
) -> Membership | EffectiveMembership:
    membership = get_membership(user, organization_id)
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="You are not a member of this organization"
        )
    if not role_at_least(membership.role, minimum):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"This action requires the '{minimum.value}' role or higher (you are '{membership.role.value}')",
        )
    return membership
