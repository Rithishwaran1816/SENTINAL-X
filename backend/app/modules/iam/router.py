"""Authentication API endpoints (`/api/v1/auth`)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.deps import (
    get_app_settings,
    get_current_user,
    get_db_session,
    get_rate_limiter,
    get_request_id,
)
from backend.app.core.config import Settings
from backend.app.core.errors import AuthenticationError
from backend.app.core.rate_limit import RateLimiter
from backend.app.core.security import Role, create_access_token
from backend.app.modules.audit.service import record_audit_event
from backend.app.modules.iam.models import User
from backend.app.modules.iam.schemas import LoginRequest, TokenResponse, UserResponse
from backend.app.modules.iam.service import authenticate_user

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
    limiter: RateLimiter = Depends(get_rate_limiter),
    request_id: str | None = Depends(get_request_id),
) -> TokenResponse:
    if settings.rate_limit_enabled:
        client_host = request.client.host if request.client else "unknown"
        await limiter.check(
            f"login:{client_host}", limit=settings.rate_limit_login_per_minute
        )

    user = await authenticate_user(session, payload.username, payload.password)
    if user is None:
        await record_audit_event(
            session,
            actor_user_id=None,
            actor_username=payload.username[:128],
            actor_role="anonymous",
            action="auth.login",
            resource_type="user",
            request_id=request_id,
            result="denied",
        )
        await session.commit()
        raise AuthenticationError("Invalid credentials.")

    token, exp = create_access_token(
        user_id=user.id,
        username=user.username,
        role=Role(user.role),
        settings=settings,
    )
    await record_audit_event(
        session,
        actor_user_id=user.id,
        actor_username=user.username,
        actor_role=user.role,
        action="auth.login",
        resource_type="user",
        resource_id=str(user.id),
        request_id=request_id,
        result="success",
    )
    await session.commit()

    return TokenResponse(
        access_token=token,
        expires_at=exp,
        user=UserResponse.model_validate(user),
    )


@router.get("/me", response_model=UserResponse)
async def me(current_user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse.model_validate(current_user)
