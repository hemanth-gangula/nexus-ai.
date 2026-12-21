from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.exceptions import DuplicateEmailError, InvalidCredentialsError
from app.models.user import User
from app.schemas.auth import (
    ChangePasswordRequest,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserOut,
)
from app.security.jwt import TokenError, create_access_token, decode_token
from app.security.rate_limit import AUTH_LIMIT, ip_key, limiter
from app.services.audit_service import RequestMeta, get_request_meta
from app.services.auth_service import AuthService
from app.services.organization_service import OrgServiceError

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

    access_token, refresh_token = service.issue_tokens(user)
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

    access_token, refresh_token = service.issue_tokens(user)
    return TokenResponse(access_token=access_token, refresh_token=refresh_token)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(data: RefreshRequest, session: AsyncSession = Depends(get_db)):
    try:
        user_id = decode_token(data.refresh_token, expected_type="refresh")
    except TokenError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)) from exc

    from app.repositories.user_repository import UserRepository

    user = await UserRepository(session).get_by_id(user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    new_access_token = create_access_token(user.id)
    return TokenResponse(access_token=new_access_token, refresh_token=data.refresh_token)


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


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
@limiter.limit(AUTH_LIMIT, key_func=ip_key)
async def change_password(
    request: Request,
    data: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    session: AsyncSession = Depends(get_db),
    meta: RequestMeta = Depends(get_request_meta),
):
    try:
        await AuthService(session, meta).change_password(current_user, data.current_password, data.new_password)
    except InvalidCredentialsError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
