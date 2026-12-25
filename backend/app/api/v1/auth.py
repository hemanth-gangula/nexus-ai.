import logging
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_session_user
from app.core.database import get_db, get_session_factory
from app.email.sender import EmailSender, get_email_sender
from app.core.exceptions import DuplicateEmailError, InvalidCredentialsError
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    ResetTokenCheck,
    TokenResponse,
    UserOut,
)
from app.security.rate_limit import AUTH_LIMIT, ip_key, limiter
from app.security.refresh_cookie import (
    clear_refresh_cookie,
    read_refresh_cookie,
    require_allowed_origin,
    set_refresh_cookie,
)
from app.services.audit_service import RequestMeta, get_request_meta
from app.services.auth_service import AuthService
from app.services.organization_service import OrgServiceError
from app.services.password_reset_service import PasswordResetService, ResetLinkInvalid
from app.services.token_service import RefreshRejected, TokenService

logger = logging.getLogger("nexus.auth")
router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit(AUTH_LIMIT, key_func=ip_key)
async def register(
    request: Request,
    response: Response,
    data: RegisterRequest,
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    service = AuthService(session, meta)
    try:
        user = await service.register(data)
    except DuplicateEmailError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except OrgServiceError as exc:  # invalid/expired/mismatched invitation
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    access_token, refresh_token = await service.issue_tokens(user)
    set_refresh_cookie(response, refresh_token)
    return TokenResponse(access_token=access_token)


@router.post("/login", response_model=TokenResponse)
@limiter.limit(AUTH_LIMIT, key_func=ip_key)
async def login(
    request: Request,
    response: Response,
    data: LoginRequest,
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    service = AuthService(session, meta)
    try:
        user = await service.authenticate(data.email, data.password)
    except InvalidCredentialsError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc

    access_token, refresh_token = await service.issue_tokens(user)
    set_refresh_cookie(response, refresh_token)
    return TokenResponse(access_token=access_token)


@router.post("/refresh", response_model=TokenResponse)
@limiter.limit("30/minute", key_func=ip_key)
async def refresh(
    request: Request,
    response: Response,
    data: RefreshRequest | None = None,
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    """Exchanges the refresh cookie for a new access token and a new cookie.
    Each refresh token works once (see TokenService.rotate)."""
    require_allowed_origin(request)
    token = read_refresh_cookie(request) or (data.refresh_token if data else None)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not signed in")
    try:
        access_token, refresh_token = await TokenService(session).rotate(token, meta.user_agent)
    except RefreshRejected as exc:
        # The error response must carry the cookie removal, so build it here.
        failure = JSONResponse(status_code=status.HTTP_401_UNAUTHORIZED, content={"detail": str(exc)})
        clear_refresh_cookie(failure)
        return failure
    set_refresh_cookie(response, refresh_token)
    return TokenResponse(access_token=access_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(
    request: Request,
    response: Response,
    data: LogoutRequest | None = None,
    session: AsyncSession = Depends(get_db),
):
    """Ends this session: its refresh token stops working and the cookie is removed. Always 204."""
    require_allowed_origin(request)
    token = read_refresh_cookie(request) or (data.refresh_token if data else None)
    if token:
        await TokenService(session).revoke_token(token)
    clear_refresh_cookie(response)


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
async def logout_all(
    response: Response, current_user: User = Depends(get_session_user), session: AsyncSession = Depends(get_db)
):
    """Signs the user out on every device, this one included."""
    await TokenService(session).revoke_all(current_user)
    await session.commit()
    clear_refresh_cookie(response)


@router.get("/me", response_model=UserOut)
async def me(current_user: User = Depends(get_session_user)):
    return UserOut(
        id=current_user.id,
        email=current_user.email,
        full_name=current_user.full_name,
        is_active=current_user.is_active,
        memberships=[
            {
                "organization_id": m.organization_id,
                "organization_name": m.organization.name,
                "role": m.role,
            }
            for m in current_user.memberships
        ],
    )


def _get_email_sender_dependency() -> EmailSender:
    return get_email_sender()


async def _send_reset_link(session_factory, sender: EmailSender, email: str, meta: RequestMeta) -> None:
    try:
        async with session_factory() as session:
            message = await PasswordResetService(session, sender, meta).request_reset(email)
        if message is not None:
            await sender.send(message)
    except Exception:  # noqa: BLE001 - runs after the response; nobody else would see it
        logger.exception("Password reset email failed")


@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED)
@limiter.limit("5/minute", key_func=ip_key)
async def forgot_password(
    request: Request,
    data: ForgotPasswordRequest,
    background: BackgroundTasks,
    session_factory: Callable[[], Any] = Depends(get_session_factory),
    sender: EmailSender = Depends(_get_email_sender_dependency),
    meta: RequestMeta = Depends(get_request_meta),
):
    """Emails a reset link if the address has an account. Same answer and the same
    response time either way: the lookup, the link and the email all happen after
    the response, so timing can't reveal who has an account."""
    background.add_task(_send_reset_link, session_factory, sender, str(data.email), meta)
    return {"detail": "If that email has an account, a reset link is on its way."}


@router.post("/reset-password/check", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit(AUTH_LIMIT, key_func=ip_key)
async def check_reset_link(request: Request, data: ResetTokenCheck, session: AsyncSession = Depends(get_db)):
    """Lets the reset page say up front that a link is no longer valid."""
    try:
        await PasswordResetService(session, get_email_sender()).check(data.token)
    except ResetLinkInvalid as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit(AUTH_LIMIT, key_func=ip_key)
async def reset_password(
    request: Request,
    data: ResetPasswordRequest,
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    """Sets a new password from an emailed link and signs out every session."""
    try:
        await PasswordResetService(session, get_email_sender(), meta).reset(data.token, data.new_password)
    except ResetLinkInvalid as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.post("/change-password", response_model=TokenResponse)
@limiter.limit(AUTH_LIMIT, key_func=ip_key)
async def change_password(
    request: Request,
    response: Response,
    data: ChangePasswordRequest,
    current_user: User = Depends(get_session_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    """Changes the password and ends every other session; returns fresh tokens for this one."""
    service = AuthService(session, meta)
    try:
        await service.change_password(current_user, data.current_password, data.new_password)
    except InvalidCredentialsError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    access_token, refresh_token = await service.issue_tokens(current_user)
    set_refresh_cookie(response, refresh_token)
    return TokenResponse(access_token=access_token)
