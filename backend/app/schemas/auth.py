import uuid

from pydantic import BaseModel, EmailStr, Field

from app.models.membership import OrgRole


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=255)
    organization_name: str = Field(min_length=1, max_length=255)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    refresh_token: str


class MembershipOut(BaseModel):
    organization_id: uuid.UUID
    organization_name: str
    role: OrgRole

    model_config = {"from_attributes": True}


class UserOut(BaseModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    is_active: bool
    memberships: list[MembershipOut] = []

    model_config = {"from_attributes": True}
