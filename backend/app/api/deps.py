import uuid
from collections.abc import AsyncGenerator

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.membership import Membership, OrgRole
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.security.rbac import require_org_role
from app.security.jwt import TokenError, decode_token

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
    try:
        user_id = decode_token(token, expected_type="access")
    except TokenError as exc:
        raise credentials_error from exc

    user = await UserRepository(session).get_by_id(user_id)
    if user is None or not user.is_active:
        raise credentials_error
    return user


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
