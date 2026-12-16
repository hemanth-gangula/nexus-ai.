import uuid
from collections.abc import AsyncGenerator

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.membership import Membership, OrgRole
from app.models.user import User
from app.repositories.user_repository import UserRepository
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


def require_role(*allowed_roles: OrgRole):
    """Dependency factory enforcing that the current user holds one of
    `allowed_roles` within the organization identified by the `organization_id`
    path/query parameter - the sole tenant-isolation checkpoint for
    role-gated endpoints."""

    async def _check(
        organization_id: uuid.UUID,
        current_user: User = Depends(get_current_user),
    ) -> Membership:
        membership = next(
            (m for m in current_user.memberships if m.organization_id == organization_id), None
        )
        if membership is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You are not a member of this organization",
            )
        if membership.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{membership.role.value}' is not permitted to perform this action",
            )
        return membership

    return _check
