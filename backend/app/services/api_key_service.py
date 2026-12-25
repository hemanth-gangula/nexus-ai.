"""Create, list, revoke and authenticate organization API keys."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.api_key import ApiKey
from app.models.membership import OrgRole
from app.models.user import User
from app.security.api_keys import DISPLAY_PREFIX_LENGTH, ApiKeyScope, generate_key, hash_key
from app.security.rbac import ROLE_RANK, get_membership
from app.services.audit_service import AuditAction, AuditService, RequestMeta

MAX_ACTIVE_KEYS_PER_ORG = 25
KEY_ROLES = (OrgRole.VIEWER, OrgRole.ANALYST, OrgRole.ADMIN)
# last_used_at is a hint for people deciding which keys to revoke; writing it
# on every request would cost a commit per call.
LAST_USED_RESOLUTION = timedelta(minutes=1)


class ApiKeyError(Exception):
    pass


@dataclass(frozen=True)
class CreatedKey:
    key: ApiKey
    secret: str


def _aware(value: datetime | None) -> datetime | None:
    # SQLite (tests) hands back naive datetimes; Postgres returns aware ones.
    if value is not None and value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value


class ApiKeyService:
    def __init__(self, session: AsyncSession, meta: RequestMeta | None = None):
        self.session = session
        self.meta = meta

    async def list(self, organization_id: uuid.UUID) -> list[ApiKey]:
        result = await self.session.execute(
            select(ApiKey).where(ApiKey.organization_id == organization_id).order_by(ApiKey.created_at.desc())
        )
        return list(result.scalars())

    async def create(
        self, actor: User, organization_id: uuid.UUID, name: str, role: OrgRole, expires_in_days: int | None
    ) -> CreatedKey:
        if role not in KEY_ROLES:
            raise ApiKeyError("An API key can be viewer, analyst or admin.")
        membership = get_membership(actor, organization_id)
        if membership is None or ROLE_RANK[role] > ROLE_RANK[membership.role]:
            raise ApiKeyError("You can't create a key with more access than you have.")
        active = [k for k in await self.list(organization_id) if k.revoked_at is None]
        if len(active) >= MAX_ACTIVE_KEYS_PER_ORG:
            raise ApiKeyError(f"An organization can have at most {MAX_ACTIVE_KEYS_PER_ORG} active keys.")

        secret = generate_key()
        key = ApiKey(
            organization_id=organization_id,
            created_by_user_id=actor.id,
            name=name.strip(),
            prefix=secret[:DISPLAY_PREFIX_LENGTH],
            key_hash=hash_key(secret),
            role=role.value,
            expires_at=datetime.now(UTC) + timedelta(days=expires_in_days) if expires_in_days else None,
        )
        self.session.add(key)
        await self.session.flush()
        AuditService(self.session).record(
            organization_id,
            AuditAction.API_KEY_CREATED,
            actor,
            resource_type="api_key",
            resource_id=key.id,
            details={"name": key.name, "role": key.role, "prefix": key.prefix},
            meta=self.meta,
        )
        await self.session.commit()
        return CreatedKey(key=key, secret=secret)

    async def revoke(self, actor: User, organization_id: uuid.UUID, key_id: uuid.UUID) -> ApiKey:
        key = await self.session.get(ApiKey, key_id)
        if key is None or key.organization_id != organization_id:
            raise LookupError("API key not found")
        if key.revoked_at is None:
            key.revoked_at = datetime.now(UTC)
            AuditService(self.session).record(
                organization_id,
                AuditAction.API_KEY_REVOKED,
                actor,
                resource_type="api_key",
                resource_id=key.id,
                details={"name": key.name, "prefix": key.prefix},
                meta=self.meta,
            )
            await self.session.commit()
        return key

    async def authenticate(self, secret: str) -> tuple[uuid.UUID, ApiKeyScope] | None:
        """The creator's user id and the key's scope, or None if the key is
        unknown, revoked or expired."""
        result = await self.session.execute(select(ApiKey).where(ApiKey.key_hash == hash_key(secret)))
        key = result.scalar_one_or_none()
        now = datetime.now(UTC)
        if key is None or key.revoked_at is not None:
            return None
        if key.expires_at is not None and _aware(key.expires_at) <= now:
            return None
        try:
            role = OrgRole(key.role)
        except ValueError:
            return None
        scope = ApiKeyScope(key_id=key.id, organization_id=key.organization_id, role=role, prefix=key.prefix)
        user_id = key.created_by_user_id
        last_used = _aware(key.last_used_at)
        if last_used is None or now - last_used >= LAST_USED_RESOLUTION:
            await self.session.execute(update(ApiKey).where(ApiKey.id == key.id).values(last_used_at=now))
            await self.session.commit()
        return user_id, scope
