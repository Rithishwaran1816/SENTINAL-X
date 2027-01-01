"""Case Management & Chain-of-Custody API (`/api/v1/cases`)."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.deps import (
    get_db_session,
    get_request_id,
    get_storage,
    require_permission,
)
from backend.app.core.errors import NotFoundError, StorageError
from backend.app.modules.audit.schemas import AuditEventResponse, AuditListResponse
from backend.app.modules.cases.models import CaseEvidence, CaseStatus
from backend.app.modules.cases.schemas import (
    CaseCreateRequest,
    CaseEvidenceAssociateRequest,
    CaseEvidenceDetachRequest,
    CaseEvidenceIntegrityResponse,
    CaseEvidenceListResponse,
    CaseEvidenceResponse,
    CaseListResponse,
    CaseResponse,
    CaseStatusUpdateRequest,
    CaseUpdateRequest,
    CustodyEventListResponse,
    CustodyEventResponse,
    InvestigatorAssignRequest,
    InvestigatorListResponse,
    InvestigatorResponse,
)
from backend.app.modules.cases.service import (
    assign_investigator,
    associate_evidence,
    create_case,
    detach_evidence,
    get_authorised_case,
    list_authorised_cases,
    list_case_activity,
    list_case_custody,
    list_case_evidence,
    list_investigators,
    record_custody_event,
    remove_investigator,
    transition_case_status,
    update_case,
)
from backend.app.modules.evidence.models import EvidenceItem
from backend.app.modules.evidence.storage import SeaweedFSStorageAdapter
from backend.app.modules.iam.models import User

router = APIRouter(prefix="/cases", tags=["cases"])


def _to_case_evidence_response(
    link: CaseEvidence, ev: EvidenceItem
) -> CaseEvidenceResponse:
    return CaseEvidenceResponse(
        id=link.id,
        case_id=link.case_id,
        evidence_id=link.evidence_id,
        display_filename=ev.display_filename,
        mime_type=ev.mime_type,
        file_size_bytes=ev.file_size_bytes,
        sha256_hex=ev.sha256_hex,
        blake3_hex=ev.blake3_hex,
        object_version_id=ev.object_version_id,
        retention_mode=ev.retention_mode,
        retain_until_utc=ev.retain_until_utc,
        legal_hold_status=ev.legal_hold_status,
        integrity_status=ev.integrity_status,
        association_status=link.status,
        associated_by_user_id=link.associated_by_user_id,
        associated_at=link.associated_at,
        reason=link.reason,
        detached_at=link.detached_at,
        detached_by_user_id=link.detached_by_user_id,
        detach_reason=link.detach_reason,
    )


@router.post("", response_model=CaseResponse, status_code=status.HTTP_201_CREATED)
async def create_case_endpoint(
    payload: CaseCreateRequest,
    user: User = Depends(require_permission("case:create")),
    session: AsyncSession = Depends(get_db_session),
    request_id: str | None = Depends(get_request_id),
) -> CaseResponse:
    case = await create_case(
        session, payload=payload, actor=user, request_id=request_id
    )
    return CaseResponse.model_validate(case)


@router.get("", response_model=CaseListResponse)
async def list_cases_endpoint(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    status_filter: CaseStatus | None = Query(default=None, alias="status"),
    user: User = Depends(require_permission("case:read")),
    session: AsyncSession = Depends(get_db_session),
) -> CaseListResponse:
    items, total = await list_authorised_cases(
        session, actor=user, limit=limit, offset=offset, status_filter=status_filter
    )
    return CaseListResponse(
        items=[CaseResponse.model_validate(c) for c in items], total=total
    )


@router.get("/{case_id}", response_model=CaseResponse)
async def get_case_endpoint(
    case_id: UUID,
    user: User = Depends(require_permission("case:read")),
    session: AsyncSession = Depends(get_db_session),
) -> CaseResponse:
    case = await get_authorised_case(session, case_id=case_id, actor=user)
    return CaseResponse.model_validate(case)


@router.patch("/{case_id}", response_model=CaseResponse)
async def update_case_endpoint(
    case_id: UUID,
    payload: CaseUpdateRequest,
    user: User = Depends(require_permission("case:update")),
    session: AsyncSession = Depends(get_db_session),
    request_id: str | None = Depends(get_request_id),
) -> CaseResponse:
    case = await update_case(
        session, case_id=case_id, payload=payload, actor=user, request_id=request_id
    )
    return CaseResponse.model_validate(case)


@router.post("/{case_id}/status", response_model=CaseResponse)
async def change_case_status_endpoint(
    case_id: UUID,
    payload: CaseStatusUpdateRequest,
    user: User = Depends(require_permission("case:update")),
    session: AsyncSession = Depends(get_db_session),
    request_id: str | None = Depends(get_request_id),
) -> CaseResponse:
    case = await transition_case_status(
        session,
        case_id=case_id,
        new_status=payload.status,
        reason=payload.reason,
        actor=user,
        request_id=request_id,
    )
    return CaseResponse.model_validate(case)


@router.get("/{case_id}/activity", response_model=AuditListResponse)
async def list_case_activity_endpoint(
    case_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(require_permission("case:read")),
    session: AsyncSession = Depends(get_db_session),
) -> AuditListResponse:
    items, total = await list_case_activity(
        session, case_id=case_id, actor=user, limit=limit, offset=offset
    )
    return AuditListResponse(
        items=[AuditEventResponse.model_validate(i) for i in items], total=total
    )


@router.post(
    "/{case_id}/investigators",
    response_model=InvestigatorResponse,
    status_code=status.HTTP_201_CREATED,
)
async def assign_investigator_endpoint(
    case_id: UUID,
    payload: InvestigatorAssignRequest,
    user: User = Depends(require_permission("case:assign")),
    session: AsyncSession = Depends(get_db_session),
    request_id: str | None = Depends(get_request_id),
) -> InvestigatorResponse:
    assignment, target = await assign_investigator(
        session,
        case_id=case_id,
        target_user_id=payload.user_id,
        reason=payload.reason,
        actor=user,
        request_id=request_id,
    )
    return InvestigatorResponse(
        id=assignment.id,
        case_id=assignment.case_id,
        user_id=target.id,
        username=target.username,
        role=target.role,
        assigned_by_user_id=assignment.assigned_by_user_id,
        assigned_at=assignment.assigned_at,
    )


@router.delete(
    "/{case_id}/investigators/{user_id}", status_code=status.HTTP_204_NO_CONTENT
)
async def remove_investigator_endpoint(
    case_id: UUID,
    user_id: UUID,
    user: User = Depends(require_permission("case:assign")),
    session: AsyncSession = Depends(get_db_session),
    request_id: str | None = Depends(get_request_id),
) -> None:
    await remove_investigator(
        session,
        case_id=case_id,
        target_user_id=user_id,
        actor=user,
        request_id=request_id,
    )


@router.get("/{case_id}/investigators", response_model=InvestigatorListResponse)
async def list_investigators_endpoint(
    case_id: UUID,
    user: User = Depends(require_permission("case:read")),
    session: AsyncSession = Depends(get_db_session),
) -> InvestigatorListResponse:
    rows = await list_investigators(session, case_id=case_id, actor=user)
    items = [
        InvestigatorResponse(
            id=a.id,
            case_id=a.case_id,
            user_id=u.id,
            username=u.username,
            role=u.role,
            assigned_by_user_id=a.assigned_by_user_id,
            assigned_at=a.assigned_at,
        )
        for a, u in rows
    ]
    return InvestigatorListResponse(items=items, total=len(items))


@router.post(
    "/{case_id}/evidence",
    response_model=CaseEvidenceResponse,
    status_code=status.HTTP_201_CREATED,
)
async def associate_evidence_endpoint(
    case_id: UUID,
    payload: CaseEvidenceAssociateRequest,
    user: User = Depends(require_permission("case:associate_evidence")),
    session: AsyncSession = Depends(get_db_session),
    request_id: str | None = Depends(get_request_id),
) -> CaseEvidenceResponse:
    link, ev = await associate_evidence(
        session,
        case_id=case_id,
        evidence_id=payload.evidence_id,
        reason=payload.reason,
        actor=user,
        request_id=request_id,
    )
    return _to_case_evidence_response(link, ev)


@router.get("/{case_id}/evidence", response_model=CaseEvidenceListResponse)
async def list_case_evidence_endpoint(
    case_id: UUID,
    include_detached: bool = Query(default=False),
    user: User = Depends(require_permission("case:read")),
    session: AsyncSession = Depends(get_db_session),
) -> CaseEvidenceListResponse:
    rows = await list_case_evidence(
        session, case_id=case_id, actor=user, include_detached=include_detached
    )
    items = [_to_case_evidence_response(link, ev) for link, ev in rows]
    return CaseEvidenceListResponse(items=items, total=len(items))


@router.post(
    "/{case_id}/evidence/{evidence_id}/detach", response_model=CaseEvidenceResponse
)
async def detach_evidence_endpoint(
    case_id: UUID,
    evidence_id: UUID,
    payload: CaseEvidenceDetachRequest,
    user: User = Depends(require_permission("case:associate_evidence")),
    session: AsyncSession = Depends(get_db_session),
    request_id: str | None = Depends(get_request_id),
) -> CaseEvidenceResponse:
    link = await detach_evidence(
        session,
        case_id=case_id,
        evidence_id=evidence_id,
        reason=payload.reason,
        actor=user,
        request_id=request_id,
    )
    rows = await list_case_evidence(
        session, case_id=case_id, actor=user, include_detached=True
    )
    for row_link, ev in rows:
        if row_link.id == link.id:
            return _to_case_evidence_response(row_link, ev)
    raise NotFoundError("Detached association not found.")


@router.get(
    "/{case_id}/evidence/{evidence_id}/integrity",
    response_model=CaseEvidenceIntegrityResponse,
)
async def get_case_evidence_integrity_endpoint(
    case_id: UUID,
    evidence_id: UUID,
    user: User = Depends(require_permission("integrity:read")),
    session: AsyncSession = Depends(get_db_session),
    storage: SeaweedFSStorageAdapter = Depends(get_storage),
    request_id: str | None = Depends(get_request_id),
) -> CaseEvidenceIntegrityResponse:
    case = await get_authorised_case(session, case_id=case_id, actor=user)
    rows = await list_case_evidence(
        session, case_id=case.id, actor=user, include_detached=False
    )
    matched = next(((lnk, ev) for lnk, ev in rows if ev.id == evidence_id), None)
    if matched is None:
        raise NotFoundError("Evidence item is not actively associated with this case.")
    _, ev = matched

    verified_at = datetime.now(UTC)
    storage_verified = False
    try:
        meta = storage.head_object_lock(
            key=ev.storage_key, version_id=ev.object_version_id
        )
        storage_verified = (
            meta.version_id == ev.object_version_id
            and meta.content_length == ev.file_size_bytes
        )
    except StorageError, OSError:
        storage_verified = False

    await record_custody_event(
        session,
        evidence_id=ev.id,
        case_id=case.id,
        event_type="INTEGRITY_VERIFIED"
        if storage_verified
        else "INTEGRITY_CHECK_FAILED",
        actor=user,
        reason="Case-context storage metadata verification",
        request_id=request_id,
        metadata={
            "object_version_id": ev.object_version_id,
            "storage_verified": storage_verified,
        },
    )
    await session.commit()

    return CaseEvidenceIntegrityResponse(
        case_id=case.id,
        evidence_id=ev.id,
        original_filename=ev.original_filename,
        sha256_hex=ev.sha256_hex,
        blake3_hex=ev.blake3_hex,
        object_version_id=ev.object_version_id,
        retention_mode=ev.retention_mode,
        retain_until_utc=ev.retain_until_utc,
        legal_hold_status=ev.legal_hold_status,
        integrity_status=ev.integrity_status,
        storage_verified=storage_verified,
        verified_at=verified_at,
    )


@router.get("/{case_id}/custody", response_model=CustodyEventListResponse)
async def list_case_custody_endpoint(
    case_id: UUID,
    evidence_id: UUID | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(require_permission("custody:read")),
    session: AsyncSession = Depends(get_db_session),
) -> CustodyEventListResponse:
    items, total = await list_case_custody(
        session,
        case_id=case_id,
        actor=user,
        evidence_id=evidence_id,
        limit=limit,
        offset=offset,
    )
    return CustodyEventListResponse(
        items=[CustodyEventResponse.model_validate(i) for i in items], total=total
    )
