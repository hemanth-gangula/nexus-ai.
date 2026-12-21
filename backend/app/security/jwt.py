import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from jose import JWTError, jwt

from app.core.config import get_settings

settings = get_settings()


class TokenError(Exception):
    pass


def _create_token(
    subject: uuid.UUID,
    token_type: Literal["access", "refresh"],
    expires_delta: timedelta,
    extra: dict[str, Any] | None = None,
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(subject),
        "type": token_type,
        "iat": now,
        "exp": now + expires_delta,
        **(extra or {}),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def refresh_token_lifetime() -> timedelta:
    return timedelta(days=settings.jwt_refresh_token_expire_days)


def create_access_token(user_id: uuid.UUID, version: int = 0) -> str:
    return _create_token(
        user_id, "access", timedelta(minutes=settings.jwt_access_token_expire_minutes), {"ver": version}
    )


def create_refresh_token(user_id: uuid.UUID, jti: uuid.UUID, version: int = 0) -> str:
    return _create_token(user_id, "refresh", refresh_token_lifetime(), {"jti": str(jti), "ver": version})


def decode_claims(token: str, expected_type: Literal["access", "refresh"]) -> dict[str, Any]:
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
    except JWTError as exc:
        raise TokenError("Invalid or expired token") from exc

    if payload.get("type") != expected_type:
        raise TokenError(f"Expected a {expected_type} token")
    try:
        payload["sub"] = uuid.UUID(payload["sub"])
    except (KeyError, ValueError) as exc:
        raise TokenError("Token missing a valid subject") from exc
    return payload


def decode_token(token: str, expected_type: Literal["access", "refresh"]) -> uuid.UUID:
    return decode_claims(token, expected_type)["sub"]
