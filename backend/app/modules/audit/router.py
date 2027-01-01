"""Audit query API (`/api/v1/audit`) — strictly read-only & RBAC protected."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.deps import get_db_session, require_permission
from backend.app.modules.audit.schemas import AuditEventResponse, AuditListResponse
from backend.app.modules.audit.service import list_audit_events
from backend.app.modules.iam.models import User

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("", response_model=AuditListResponse)
async def list_audit(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    action: str | None = Query(default=None, max_length=128),
    resource_id: str | None = Query(default=None, max_length=128),
    _user: User = Depends(require_permission("audit:read")),
    session: AsyncSession = Depends(get_db_session),
) -> AuditListResponse:
    items, total = await list_audit_events(
        session,
        limit=limit,
        offset=offset,
        action=action,
        resource_id=resource_id,
    )
    return AuditListResponse(
        items=[AuditEventResponse.model_validate(i) for i in items],
        total=total,
    )
