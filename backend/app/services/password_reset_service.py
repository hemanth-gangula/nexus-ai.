"""Forgot-password flow: request a one-time link by email, then set a new password.

The request endpoint answers the same way whether or not the email has an
account, so it can't be used to find out who is registered.
"""

import hashlib
import html
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.email.sender import EmailMessage, EmailSender
from app.models.password_reset import PasswordResetToken
from app.models.user import User
from app.repositories.user_repository import UserRepository
from app.security.password import hash_password
from app.services.audit_service import AuditAction, AuditService, RequestMeta
from app.services.token_service import TokenService


class ResetLinkInvalid(Exception):
    pass


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


class PasswordResetService:
    def __init__(self, session: AsyncSession, sender: EmailSender, meta: RequestMeta | None = None):
        self.session = session
        self.sender = sender
        self.meta = meta
        self.settings = get_settings()

    def _audit(self, user: User, action: str) -> None:
        audit = AuditService(self.session)
        for m in user.memberships:
            audit.record(m.organization_id, action, user, "user", user.id, None, self.meta)

    async def request_reset(self, email: str) -> EmailMessage | None:
        """Records a new link and returns the email to send (None if there's no such account).

        Sending is left to the caller, so the HTTP response can go out first: if the
        response waited for the email, its timing would reveal which emails have accounts.
        """
        user = await UserRepository(self.session).get_by_email(email)
        if user is None or not user.is_active:
            return None
        # Only the newest link works.
        await self.session.execute(
            update(PasswordResetToken)
            .where(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
            .values(used_at=_now())
        )
        token = secrets.token_urlsafe(32)
        self.session.add(
            PasswordResetToken(
                user_id=user.id,
                token_hash=_hash(token),
                expires_at=_now() + timedelta(minutes=self.settings.password_reset_expire_minutes),
            )
        )
        self._audit(user, AuditAction.PASSWORD_RESET_REQUESTED)
        await self.session.commit()

        link = f"{self.settings.frontend_base_url.rstrip('/')}/reset-password?token={token}"
        minutes = self.settings.password_reset_expire_minutes
        name = user.full_name or "there"
        return (
            EmailMessage(
                to=user.email,
                subject="Reset your NEXUS AI password",
                text=(
                    f"Hi {name},\n\nSomeone asked to reset the password for your NEXUS AI account.\n"
                    f"Open this link to choose a new one (it works once, for {minutes} minutes):\n\n{link}\n\n"
                    "If it wasn't you, ignore this email: your password stays the same."
                ),
                html=(
                    f"<p>Hi {html.escape(name)},</p>"
                    "<p>Someone asked to reset the password for your NEXUS AI account.</p>"
                    f'<p><a href="{html.escape(link)}">Choose a new password</a> '
                    f"(the link works once, for {minutes} minutes).</p>"
                    "<p>If it wasn't you, ignore this email: your password stays the same.</p>"
                ),
            )
        )

    async def _valid_row(self, token: str) -> PasswordResetToken:
        row = (
            await self.session.execute(select(PasswordResetToken).where(PasswordResetToken.token_hash == _hash(token)))
        ).scalar_one_or_none()
        if row is None or row.used_at is not None or _aware(row.expires_at) <= _now():
            raise ResetLinkInvalid("This reset link is invalid or has expired. Request a new one.")
        return row

    async def check(self, token: str) -> None:
        await self._valid_row(token)

    async def reset(self, token: str, new_password: str) -> None:
        row = await self._valid_row(token)
        user = await UserRepository(self.session).get_by_id(row.user_id)
        if user is None or not user.is_active:
            raise ResetLinkInvalid("This reset link is invalid or has expired. Request a new one.")
        row.used_at = _now()
        user.hashed_password = hash_password(new_password)
        # Whoever knew the old password is signed out everywhere.
        await TokenService(self.session).revoke_all(user)
        self._audit(user, AuditAction.PASSWORD_RESET)
        await self.session.commit()
