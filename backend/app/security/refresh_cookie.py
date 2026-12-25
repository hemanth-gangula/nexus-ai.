"""The refresh token travels in an HttpOnly cookie, so page scripts (and
any script injected into the page) can never read it. Only the auth
endpoints receive it: the cookie's path is the auth prefix."""

from fastapi import HTTPException, Request, Response, status

from app.core.config import get_settings
from app.security.jwt import refresh_token_lifetime

COOKIE_NAME = "nexus_refresh"
COOKIE_PATH = "/api/v1/auth"


def set_refresh_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=int(refresh_token_lifetime().total_seconds()),
        path=COOKIE_PATH,
        domain=settings.refresh_cookie_domain or None,
        secure=settings.refresh_cookie_is_secure,
        httponly=True,
        samesite=settings.refresh_cookie_samesite,
    )


def clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        COOKIE_NAME,
        path=COOKIE_PATH,
        domain=settings.refresh_cookie_domain or None,
        secure=settings.refresh_cookie_is_secure,
        httponly=True,
        samesite=settings.refresh_cookie_samesite,
    )


def read_refresh_cookie(request: Request) -> str | None:
    return request.cookies.get(COOKIE_NAME) or None


def require_allowed_origin(request: Request) -> None:
    """Cookie-authenticated endpoints only answer pages of our own frontend.
    Browsers always send Origin on cross-origin POSTs, so a page elsewhere
    can't make the browser use the cookie for it (e.g. to sign the user out).
    Requests without Origin (server-side clients) carry no ambient cookie risk."""
    origin = request.headers.get("origin")
    allowed = get_settings().cors_origins_list
    if origin is not None and "*" not in allowed and origin not in allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Origin not allowed")
