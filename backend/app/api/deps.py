"""Shared FastAPI dependencies: DB session, auth, RBAC, rate limiting, request ID."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from uuid import UUID

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import Settings
from backend.app.core.errors import AuthenticationError, AuthorizationError
from backend.app.core.rate_limit import RateLimiter
from backend.app.core.security import decode_access_token, has_permission
from backend.app.modules.evidence.storage import SeaweedFSStorageAdapter
from backend.app.modules.iam.models import User
from backend.app.modules.iam.service import get_active_user_by_id
from backend.app.modules.retention.service import IsolatedRetentionService


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings  # type: ignore[no-any-return]


def get_storage(request: Request) -> SeaweedFSStorageAdapter:
    return request.app.state.storage  # type: ignore[no-any-return]


def get_retention_service(request: Request) -> IsolatedRetentionService:
    return request.app.state.retention_service  # type: ignore[no-any-return]


def get_rate_limiter(request: Request) -> RateLimiter:
    return request.app.state.rate_limiter  # type: ignore[no-any-return]


def get_request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


async def get_db_session(request: Request) -> AsyncIterator[AsyncSession]:
    factory = request.app.state.session_factory
    async with factory() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


async def get_current_user(
    authorization: str | None = Header(default=None),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise AuthenticationError("Bearer access token required.")
    token = authorization.removeprefix("Bearer ").strip()
    payload = decode_access_token(token, settings)
    try:
        user_id = UUID(str(payload["sub"]))
    except ValueError as exc:
        raise AuthenticationError("Invalid user identifier in token.") from exc

    user = await get_active_user_by_id(session, user_id)
    if user is None:
        raise AuthenticationError("User account is invalid or inactive.")
    return user


def require_permission(permission: str) -> Callable[..., User]:
    def _dependency(user: User = Depends(get_current_user)) -> User:
        if not has_permission(user.role, permission):
            raise AuthorizationError(f"Missing required permission: {permission}.")
        return user

    return _dependency
