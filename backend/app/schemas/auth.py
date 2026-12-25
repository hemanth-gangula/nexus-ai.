import uuid

from pydantic import BaseModel, EmailStr, Field, model_validator

from app.models.membership import OrgRole


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=1, max_length=255)
    # Required when creating a new organization; omitted when joining an
    # existing one through an invitation link (invite_token).
    organization_name: str | None = Field(default=None, min_length=1, max_length=255)
    invite_token: str | None = Field(default=None, min_length=10, max_length=200)

    @model_validator(mode="after")
    def _org_or_invite(self) -> "RegisterRequest":
        if not self.invite_token and not self.organization_name:
            raise ValueError("organization_name is required unless registering through an invitation")
        return self


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=10, max_length=200)
    new_password: str = Field(min_length=8, max_length=128)


class ResetTokenCheck(BaseModel):
    token: str = Field(min_length=10, max_length=200)


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    """The access token only: the refresh token is set as an HttpOnly cookie."""

    access_token: str
    token_type: str = "bearer"


class RefreshRequest(BaseModel):
    # Sessions now use the cookie. A token in the body is still accepted so
    # a browser signed in before the cookie existed can move over to it once.
    refresh_token: str | None = Field(default=None, max_length=4096)


class LogoutRequest(BaseModel):
    refresh_token: str | None = Field(default=None, max_length=4096)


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
