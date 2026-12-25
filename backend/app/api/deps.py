import uuid
from collections.abc import AsyncGenerator

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.membership import Membership, OrgRole
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.security.api_keys import is_api_key
from app.security.rbac import require_org_role
from app.security.jwt import TokenError, decode_claims
from app.services.api_key_service import ApiKeyService

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login", auto_error=False)


async def get_current_user(
    token: str | None = Depends(oauth2_scheme),
    session: AsyncSession = Depends(get_db),
) -> User:
    credentials_error = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    if token is None:
        raise credentials_error
    if is_api_key(token):
        return await _user_for_api_key(token, session, credentials_error)
    try:
        claims = decode_claims(token, expected_type="access")
    except TokenError as exc:
        raise credentials_error from exc

    user = await UserRepository(session).get_by_id(claims["sub"])
    # A version mismatch means the user signed out everywhere or changed
    # their password after this token was issued.
    if user is None or not user.is_active or claims.get("ver", 0) != user.token_version:
        raise credentials_error
    user.api_key_scope = None
    return user


async def _user_for_api_key(token: str, session: AsyncSession, credentials_error: HTTPException) -> User:
    found = await ApiKeyService(session).authenticate(token)
    if found is None:
        raise credentials_error
    user_id, scope = found
    user = await UserRepository(session).get_by_id(user_id)
    if user is None or not user.is_active:
        raise credentials_error
    user.api_key_scope = scope
    return user


async def get_session_user(current_user: User = Depends(get_current_user)) -> User:
    """For account and people endpoints (profile, password, sessions,
    members, invitations, API keys): these need a person signed in, not a key."""
    if current_user.api_key_scope is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="This action needs a signed-in user, not an API key"
        )
    return current_user


def require_role(minimum: OrgRole):
    """Dependency factory for endpoints whose `organization_id` is a
    path/query parameter: enforces membership plus at least `minimum` role
    (roles are hierarchical - see app/security/rbac.py)."""

    async def _check(
        organization_id: uuid.UUID,
        current_user: User = Depends(get_current_user),
    ) -> Membership:
        return require_org_role(current_user, organization_id, minimum)

    return _check
