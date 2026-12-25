"""Issuing, rotating and revoking sign-in tokens (see app/models/refresh_token.py)."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.security.jwt import TokenError, create_access_token, create_refresh_token, decode_claims, refresh_token_lifetime


# Two tabs that load at the same moment both refresh with the same cookie.
# The second one, arriving within this window of the first, is let through
# (the session is still live) instead of being taken for a stolen token.
REUSE_GRACE_SECONDS = 20


class RefreshRejected(Exception):
    """The refresh token can't be used; the client must sign in again."""


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


class TokenService:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def issue(self, user: User, *, family_id: uuid.UUID | None = None, user_agent: str | None = None) -> tuple[str, str]:
        """New access + refresh token pair. Commits."""
        row = RefreshToken(
            id=uuid.uuid4(),
            user_id=user.id,
            family_id=family_id or uuid.uuid4(),
            expires_at=_now() + refresh_token_lifetime(),
            user_agent=(user_agent or "")[:512] or None,
        )
        self.session.add(row)
        await self.session.commit()
        return (
            create_access_token(user.id, user.token_version),
            create_refresh_token(user.id, row.id, user.token_version),
        )

    async def _row_for(self, refresh_token: str) -> tuple[dict, RefreshToken | None]:
        try:
            claims = decode_claims(refresh_token, expected_type="refresh")
            jti = uuid.UUID(claims["jti"])
        except (TokenError, KeyError, ValueError) as exc:
            raise RefreshRejected("Invalid refresh token") from exc
        return claims, await self.session.get(RefreshToken, jti)

    async def rotate(self, refresh_token: str, user_agent: str | None = None) -> tuple[str, str]:
        claims, row = await self._row_for(refresh_token)
        if row is None or row.user_id != claims["sub"]:
            raise RefreshRejected("Invalid refresh token")
        if row.revoked_at is not None:
            if await self._recently_rotated(row):
                user = await self.session.get(User, row.user_id)
                if user is not None and user.is_active and claims.get("ver", 0) == user.token_version:
                    return await self.issue(user, family_id=row.family_id, user_agent=user_agent)
            # Reuse of a token that was exchanged a while ago: treat as stolen.
            await self.revoke_family(row.family_id)
            raise RefreshRejected("This session was ended. Please sign in again.")
        if _aware(row.expires_at) <= _now():
            raise RefreshRejected("Session expired. Please sign in again.")

        user = await self.session.get(User, row.user_id)
        if user is None or not user.is_active or claims.get("ver", 0) != user.token_version:
            raise RefreshRejected("Session expired. Please sign in again.")

        row.revoked_at = _now()
        return await self.issue(user, family_id=row.family_id, user_agent=user_agent)

    async def _recently_rotated(self, row: RefreshToken) -> bool:
        """Exchanged moments ago, and the session it belongs to is still
        live (a sign-out revokes the whole family, leaving nothing live)."""
        if (_now() - _aware(row.revoked_at)).total_seconds() > REUSE_GRACE_SECONDS:
            return False
        live = await self.session.scalar(
            select(RefreshToken.id)
            .where(
                RefreshToken.family_id == row.family_id,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.expires_at > _now(),
            )
            .limit(1)
        )
        return live is not None

    async def revoke_family(self, family_id: uuid.UUID) -> None:
        await self.session.execute(
            update(RefreshToken)
            .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=_now())
        )
        await self.session.commit()

    async def revoke_token(self, refresh_token: str) -> None:
        """Sign out this session. Unknown or invalid tokens are ignored."""
        try:
            _, row = await self._row_for(refresh_token)
        except RefreshRejected:
            return
        if row is not None:
            await self.revoke_family(row.family_id)

    async def revoke_all(self, user: User) -> None:
        """Sign out everywhere: no existing access or refresh token works after this. Does not commit."""
        user.token_version += 1
        await self.session.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=_now())
        )

    async def active_sessions(self, user_id: uuid.UUID) -> int:
        rows = await self.session.execute(
            select(RefreshToken.id).where(
                RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None), RefreshToken.expires_at > _now()
            )
        )
        return len(rows.all())
