from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.exceptions import DuplicateEmailError, InvalidCredentialsError
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    LogoutRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
)
from app.security.rate_limit import AUTH_LIMIT, ip_key, limiter
from app.services.audit_service import RequestMeta, get_request_meta
from app.services.auth_service import AuthService
from app.services.organization_service import OrgServiceError
from app.services.token_service import RefreshRejected, TokenService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit(AUTH_LIMIT, key_func=ip_key)
async def register(
    request: Request,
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
    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/login", response_model=TokenResponse)
@limiter.limit(AUTH_LIMIT, key_func=ip_key)
async def login(
    request: Request,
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
    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/refresh", response_model=TokenResponse)
@limiter.limit("30/minute", key_func=ip_key)
async def refresh(
    request: Request,
    data: RefreshRequest,
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    """Exchanges a refresh token for a new pair. Each refresh token works once."""
    try:
        access_token, refresh_token = await TokenService(session).rotate(data.refresh_token, meta.user_agent)
    except RefreshRejected as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc
    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(data: LogoutRequest, session: AsyncSession = Depends(get_db)):
    """Ends this session: its refresh token stops working. Always 204."""
    await TokenService(session).revoke_token(data.refresh_token)


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
async def logout_all(current_user: User = Depends(get_current_user), session: AsyncSession = Depends(get_db)):
    """Signs the user out on every device, this one included."""
    await TokenService(session).revoke_all(current_user)
    await session.commit()


@router.get("/me", response_model=UserOut)
async def me(current_user: User = Depends(get_current_user)):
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


@router.post("/change-password", response_model=TokenResponse)
@limiter.limit(AUTH_LIMIT, key_func=ip_key)
async def change_password(
    request: Request,
    data: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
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
    return TokenResponse(access_token=access_token, refresh_token=refresh_token)
