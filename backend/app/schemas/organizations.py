import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, EmailStr, Field

from app.models.membership import OrgRole


class OrganizationOut(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    created_at: datetime
    my_role: OrgRole
    member_count: int


class OrganizationUpdateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    role: OrgRole
    is_active: bool
    joined_at: datetime


class MemberRoleUpdateRequest(BaseModel):
    role: OrgRole


class InvitationCreateRequest(BaseModel):
    email: EmailStr
    role: OrgRole = OrgRole.VIEWER


class InvitationOut(BaseModel):
    id: uuid.UUID
    email: str
    role: OrgRole
    status: str  # pending | accepted | revoked | expired
    expires_at: datetime
    created_at: datetime


class InvitationCreatedOut(InvitationOut):
    # The raw token is returned exactly once, at creation. Only its hash is
    # stored, so it can never be shown again - a lost link means re-inviting.
    token: str


class InvitationPreviewOut(BaseModel):
    organization_name: str
    email: str
    role: OrgRole
    status: str
    expires_at: datetime


class InvitationAcceptRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class AuditLogOut(BaseModel):
    id: uuid.UUID
    action: str
    actor_user_id: uuid.UUID | None
    actor_email: str | None
    resource_type: str | None
    resource_id: str | None
    details: dict[str, Any]
    ip_address: str | None
    created_at: datetime

    model_config = {"from_attributes": True}


class AuditLogPageOut(BaseModel):
    items: list[AuditLogOut]
    total: int
    limit: int
    offset: int
