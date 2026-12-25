"""Rate limiting (slowapi), wired in app/main.py.

Three tiers, all configurable in .env:
- default (RATE_LIMIT_PER_MINUTE): every endpoint, keyed per signed-in user,
  falling back to client IP for anonymous requests. Per-user rather than
  per-IP so many people behind one office NAT don't throttle each other.
- auth (AUTH_RATE_LIMIT_PER_MINUTE): login/register, keyed per IP - the
  credential-stuffing surface, where there is no user yet to key on.
- ai (AI_RATE_LIMIT_PER_MINUTE): endpoints that call Groq, per user - each
  request spends real LLM quota.

Storage is in-process memory: correct for the single-instance deployment
this project targets. Running several backend instances would need a
shared store (slowapi supports Redis via `storage_uri`).
"""

from slowapi import Limiter
from slowapi.util import get_remote_address
from starlette.requests import Request

from app.core.config import get_settings
from app.security.api_keys import hash_key, is_api_key
from app.security.jwt import TokenError, decode_token

settings = get_settings()


def user_or_ip_key(request: Request) -> str:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        if is_api_key(auth[7:]):
            return f"key:{hash_key(auth[7:])[:16]}"
        try:
            return f"user:{decode_token(auth[7:], expected_type='access')}"
        except TokenError:
            pass  # invalid token: the endpoint will 401; limit by IP meanwhile
    return f"ip:{get_remote_address(request)}"


def ip_key(request: Request) -> str:
    return f"ip:{get_remote_address(request)}"


limiter = Limiter(
    key_func=user_or_ip_key,
    default_limits=[f"{settings.rate_limit_per_minute}/minute"],
    enabled=settings.rate_limit_enabled,
)

AUTH_LIMIT = f"{settings.auth_rate_limit_per_minute}/minute"
AI_LIMIT = f"{settings.ai_rate_limit_per_minute}/minute"
