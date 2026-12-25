"""Encryption for secrets kept in the database (Fernet: AES-128-CBC with an
HMAC). The key comes from DATA_ENCRYPTION_KEY, or is derived from
JWT_SECRET_KEY when that isn't set."""

import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings


class SecretUnreadable(Exception):
    """The stored value can't be decrypted, usually because the key changed."""


def _fernet() -> Fernet:
    settings = get_settings()
    material = settings.data_encryption_key or f"nexus-data-key:{settings.jwt_secret_key}"
    key = base64.urlsafe_b64encode(hashlib.sha256(material.encode()).digest())
    return Fernet(key)


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as exc:
        raise SecretUnreadable() from exc
