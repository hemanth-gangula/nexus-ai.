"""API key format and the scope a key-authenticated request runs under."""

import hashlib
import secrets
import uuid
from dataclasses import dataclass

from app.models.membership import OrgRole

KEY_PREFIX = "nxk_"
DISPLAY_PREFIX_LENGTH = 12  # "nxk_" + 8 characters


def is_api_key(token: str | None) -> bool:
    return bool(token) and token.startswith(KEY_PREFIX)


def generate_key() -> str:
    return KEY_PREFIX + secrets.token_urlsafe(32)


def hash_key(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


@dataclass(frozen=True)
class ApiKeyScope:
    """Attached to the user object for a request made with an API key.
    `get_membership` reads it: the key sees one organization, at `role`."""

    key_id: uuid.UUID
    organization_id: uuid.UUID
    role: OrgRole
    prefix: str
