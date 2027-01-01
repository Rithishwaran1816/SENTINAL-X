"""IAM authentication and lookup service."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.security import verify_password
from backend.app.modules.iam.models import User


async def authenticate_user(
    session: AsyncSession, username: str, password: str
) -> User | None:
    """Authenticate an active user using Argon2id password verification."""
    stmt = select(User).where(User.username == username)
    user = (await session.execute(stmt)).scalar_one_or_none()
    if user is None or not user.is_active:
        return None
    if not verify_password(password, user.password_hash):
        return None
    return user


async def get_active_user_by_id(session: AsyncSession, user_id: UUID) -> User | None:
    stmt = select(User).where(User.id == user_id, User.is_active.is_(True))
    return (await session.execute(stmt)).scalar_one_or_none()
