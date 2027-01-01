"""Append-only audit event recording and querying."""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.modules.audit.models import AuditEvent


async def record_audit_event(
    session: AsyncSession,
    *,
    actor_user_id: UUID | None,
    actor_username: str,
    actor_role: str,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    request_id: str | None = None,
    result: str = "success",
    metadata: dict[str, Any] | None = None,
) -> AuditEvent:
    """Insert an append-only audit event within the caller's DB transaction."""
    event = AuditEvent(
        actor_user_id=actor_user_id,
        actor_username=actor_username,
        actor_role=actor_role,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        request_id=request_id,
        result=result,
        metadata_json=metadata or {},
    )
    session.add(event)
    await session.flush()
    return event


async def list_audit_events(
    session: AsyncSession,
    *,
    limit: int = 50,
    offset: int = 0,
    action: str | None = None,
    resource_id: str | None = None,
) -> tuple[list[AuditEvent], int]:
    filters = []
    if action:
        filters.append(AuditEvent.action == action)
    if resource_id:
        filters.append(AuditEvent.resource_id == resource_id)

    count_stmt = select(func.count()).select_from(AuditEvent)
    data_stmt = (
        select(AuditEvent)
        .order_by(AuditEvent.created_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if filters:
        count_stmt = count_stmt.where(*filters)
        data_stmt = data_stmt.where(*filters)

    total = int((await session.execute(count_stmt)).scalar_one())
    items = list((await session.execute(data_stmt)).scalars().all())
    return items, total
