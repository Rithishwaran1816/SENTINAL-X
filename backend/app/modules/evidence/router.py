"""Evidence API (`/api/v1/evidence`) — no direct downloads or retention mutations exposed."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, Request, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.api.deps import (
    get_app_settings,
    get_db_session,
    get_rate_limiter,
    get_request_id,
    get_retention_service,
    get_storage,
    require_permission,
)
from backend.app.core.config import Settings
from backend.app.core.errors import NotFoundError, StorageError
from backend.app.core.rate_limit import RateLimiter
from backend.app.modules.evidence.ingestion import ingest_evidence
from backend.app.modules.evidence.models import EvidenceItem
from backend.app.modules.evidence.schemas import (
    EvidenceIntegrityResponse,
    EvidenceListResponse,
    EvidenceResponse,
    EvidenceRetentionResponse,
)
from backend.app.modules.evidence.storage import SeaweedFSStorageAdapter
from backend.app.modules.iam.models import User
from backend.app.modules.retention.service import IsolatedRetentionService

router = APIRouter(prefix="/evidence", tags=["evidence"])


@router.post("", response_model=EvidenceResponse, status_code=status.HTTP_201_CREATED)
async def upload_evidence(
    request: Request,
    file: UploadFile = File(...),
    user: User = Depends(require_permission("evidence:upload")),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
    storage: SeaweedFSStorageAdapter = Depends(get_storage),
    limiter: RateLimiter = Depends(get_rate_limiter),
    request_id: str | None = Depends(get_request_id),
) -> EvidenceResponse:
    if settings.rate_limit_enabled:
        await limiter.check(
            f"upload:{user.id}", limit=settings.rate_limit_upload_per_minute
        )

    item = await ingest_evidence(
        session=session,
        storage=storage,
        upload=file,
        actor=user,
        settings=settings,
        request_id=request_id,
    )
    return EvidenceResponse.model_validate(item)


@router.get("", response_model=EvidenceListResponse)
async def list_evidence(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _user: User = Depends(require_permission("evidence:read")),
    session: AsyncSession = Depends(get_db_session),
) -> EvidenceListResponse:
    total = int(
        (
            await session.execute(select(func.count()).select_from(EvidenceItem))
        ).scalar_one()
    )
    items = (
        (
            await session.execute(
                select(EvidenceItem)
                .order_by(EvidenceItem.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        .scalars()
        .all()
    )
    return EvidenceListResponse(
        items=[EvidenceResponse.model_validate(i) for i in items],
        total=total,
    )


async def _get_evidence_or_404(
    session: AsyncSession, evidence_id: UUID
) -> EvidenceItem:
    item = (
        await session.execute(
            select(EvidenceItem).where(EvidenceItem.id == evidence_id)
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundError("Evidence item not found.")
    return item


@router.get("/{evidence_id}", response_model=EvidenceResponse)
async def get_evidence(
    evidence_id: UUID,
    _user: User = Depends(require_permission("evidence:read")),
    session: AsyncSession = Depends(get_db_session),
) -> EvidenceResponse:
    item = await _get_evidence_or_404(session, evidence_id)
    return EvidenceResponse.model_validate(item)


@router.get("/{evidence_id}/integrity", response_model=EvidenceIntegrityResponse)
async def get_evidence_integrity(
    evidence_id: UUID,
    _user: User = Depends(require_permission("integrity:read")),
    session: AsyncSession = Depends(get_db_session),
    storage: SeaweedFSStorageAdapter = Depends(get_storage),
) -> EvidenceIntegrityResponse:
    item = await _get_evidence_or_404(session, evidence_id)
    storage_verified = False
    try:
        meta = storage.head_object_lock(
            key=item.storage_key, version_id=item.object_version_id
        )
        storage_verified = (
            meta.version_id == item.object_version_id
            and meta.content_length == item.file_size_bytes
        )
    except StorageError, OSError:
        storage_verified = False

    return EvidenceIntegrityResponse(
        evidence_id=item.id,
        sha256_hex=item.sha256_hex,
        blake3_hex=item.blake3_hex,
        file_size_bytes=item.file_size_bytes,
        object_version_id=item.object_version_id,
        integrity_status=item.integrity_status,
        storage_verified=storage_verified,
    )


@router.get("/{evidence_id}/retention", response_model=EvidenceRetentionResponse)
async def get_evidence_retention(
    evidence_id: UUID,
    _user: User = Depends(require_permission("retention:read")),
    session: AsyncSession = Depends(get_db_session),
    retention_service: IsolatedRetentionService = Depends(get_retention_service),
) -> EvidenceRetentionResponse:
    item = await _get_evidence_or_404(session, evidence_id)

    if retention_service.is_configured:
        live = retention_service.inspect_retention_and_hold(
            key=item.storage_key,
            version_id=item.object_version_id,
        )
        return EvidenceRetentionResponse(
            evidence_id=item.id,
            storage_bucket=item.storage_bucket,
            storage_key=item.storage_key,
            object_version_id=item.object_version_id,
            retention_mode=live.retention_mode,
            retain_until_utc=live.retain_until_utc,
            legal_hold_status=live.legal_hold_status,
            source="seaweedfs_retention_service",
        )

    return EvidenceRetentionResponse(
        evidence_id=item.id,
        storage_bucket=item.storage_bucket,
        storage_key=item.storage_key,
        object_version_id=item.object_version_id,
        retention_mode=item.retention_mode,
        retain_until_utc=item.retain_until_utc,
        legal_hold_status=item.legal_hold_status,
        source="postgres_manifest",
    )
