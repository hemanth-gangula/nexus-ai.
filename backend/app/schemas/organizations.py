import uuid
from datetime import datetime
from typing import Any, Literal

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


class AIRetentionOut(BaseModel):
    # None: AI content is kept until deleted by hand.
    retention_days: int | None
    choices: list[int]
    last_run_at: datetime | None
    # AI questions whose text is older than the period and not yet removed.
    pending_interactions: int


class AIRetentionUpdate(BaseModel):
    retention_days: Literal[7, 30, 90, 180, 365] | None


class AIRetentionPurgeOut(BaseModel):
    interactions: int
    llm_calls: int
    conversations: int
    agent_conversations: int = 0
    workflow_runs: int


class SlackSettingsOut(BaseModel):
    connected: bool
    # Last characters of the webhook only; the URL itself is never returned.
    webhook_hint: str | None
    channel_label: str | None
    connected_at: datetime | None
    # Set when the saved webhook can't be used (e.g. it can't be decrypted).
    problem: str | None = None
    rules_with_slack: int


class SlackSettingsUpdate(BaseModel):
    webhook_url: str = Field(min_length=1, max_length=500)
    channel_label: str | None = Field(default=None, max_length=100)


class SlackTestOut(BaseModel):
    ok: bool
    error: str | None

