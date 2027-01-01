"""Streaming dual-hash evidence-ingestion pipeline (SHA-256 + BLAKE3 + Object Lock verification)."""

from __future__ import annotations

import hashlib
import tempfile
import uuid
from datetime import UTC, datetime
from typing import IO, Any

from blake3 import blake3
from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.core.config import Settings
from backend.app.core.errors import (
    IntegrityVerificationError,
    PayloadTooLargeError,
    ValidationError,
)
from backend.app.core.logging import get_logger
from backend.app.modules.audit.service import record_audit_event
from backend.app.modules.evidence.models import EvidenceItem
from backend.app.modules.evidence.storage import (
    ObjectLockMetadata,
    SeaweedFSStorageAdapter,
)
from backend.app.modules.evidence.validation import (
    sanitize_filename,
    validate_mime_type,
)
from backend.app.modules.iam.models import User

logger = get_logger(__name__)


def compute_dual_hashes_streaming(
    upload_stream: IO[bytes],
    target_temp: Any,
    *,
    chunk_bytes: int,
    max_bytes: int,
) -> tuple[int, str, str]:
    """Stream bytes into a spooled temp file while computing SHA-256 and BLAKE3."""
    sha256_hasher = hashlib.sha256()
    blake3_hasher = blake3()
    total = 0

    while True:
        chunk = upload_stream.read(chunk_bytes)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise PayloadTooLargeError(
                f"Evidence upload exceeds maximum allowed size ({max_bytes} bytes)."
            )
        sha256_hasher.update(chunk)
        blake3_hasher.update(chunk)
        target_temp.write(chunk)

    if total == 0:
        raise ValidationError("Empty evidence uploads are not permitted.")

    target_temp.seek(0)
    return total, sha256_hasher.hexdigest(), blake3_hasher.hexdigest()


def verify_lock_metadata(
    meta: ObjectLockMetadata,
    *,
    upload_started_utc: datetime,
    settings: Settings,
) -> tuple[bool, str]:
    """Verify Object Lock mode and retention duration match approved policy."""
    if not settings.object_storage_lock_enabled:
        return True, "lock_check_disabled"

    if not meta.version_id:
        return False, "missing_object_version_id"

    if meta.retention_mode != settings.object_storage_expected_lock_mode:
        return False, f"unexpected_retention_mode:{meta.retention_mode}"

    if meta.retain_until_utc is None:
        return False, "missing_retain_until_date"

    until_utc = meta.retain_until_utc.astimezone(UTC)
    # Allow 1-day clock/rounding slack below expected N-day default retention
    min_days = max(settings.object_storage_expected_retention_days - 1, 1)
    actual_days = (until_utc - upload_started_utc).total_seconds() / 86400.0
    if actual_days < min_days:
        return False, f"insufficient_retention_days:{actual_days:.2f}"

    return True, "verified"


async def ingest_evidence(
    *,
    session: AsyncSession,
    storage: SeaweedFSStorageAdapter,
    upload: UploadFile,
    actor: User,
    settings: Settings,
    request_id: str | None = None,
) -> EvidenceItem:
    """Execute the full streaming ingestion workflow without ever buffering large files in RAM."""
    original_filename, display_filename = sanitize_filename(upload.filename)
    mime_type = validate_mime_type(upload.content_type, settings)

    evidence_id = uuid.uuid4()
    # Never use user-provided filename as storage key
    storage_key = f"evidence/{evidence_id}/original"
    upload_started = datetime.now(UTC)

    with tempfile.SpooledTemporaryFile(max_size=1024 * 1024, mode="w+b") as tmp:
        file_size, sha256_hex, blake3_hex = compute_dual_hashes_streaming(
            upload.file,
            tmp,
            chunk_bytes=settings.evidence_stream_chunk_bytes,
            max_bytes=settings.evidence_max_upload_bytes,
        )

        # Upload using least-privilege `sentinel-app` (no lock headers; bucket default applies)
        uploaded = storage.upload_fileobj(tmp, key=storage_key, content_type=mime_type)

    # Verify Object Lock metadata on the exact uploaded version
    lock_meta = storage.head_object_lock(
        key=storage_key, version_id=uploaded.version_id
    )
    lock_ok, lock_reason = verify_lock_metadata(
        lock_meta,
        upload_started_utc=upload_started,
        settings=settings,
    )

    if lock_ok:
        ingestion_status = "verified"
        integrity_status = "verified"
        audit_action = "evidence.ingested"
        audit_result = "success"
    else:
        # Never claim ingestion succeeded if protection verification failed;
        # quarantine record and NEVER attempt to delete a potentially locked object.
        ingestion_status = "quarantined"
        integrity_status = "failed"
        audit_action = "evidence.protection_failed"
        audit_result = "quarantined"

    now_utc = datetime.now(UTC)
    item = EvidenceItem(
        id=evidence_id,
        original_filename=original_filename,
        display_filename=display_filename,
        mime_type=mime_type,
        file_size_bytes=file_size,
        sha256_hex=sha256_hex,
        blake3_hex=blake3_hex,
        storage_bucket=uploaded.bucket,
        storage_key=uploaded.key,
        object_version_id=uploaded.version_id,
        ingestion_status=ingestion_status,
        integrity_status=integrity_status,
        retention_mode=lock_meta.retention_mode,
        retain_until_utc=lock_meta.retain_until_utc.astimezone(UTC)
        if lock_meta.retain_until_utc
        else None,
        legal_hold_status=lock_meta.legal_hold_status,
        created_by_user_id=actor.id,
        request_id=request_id,
        ingested_at=now_utc if lock_ok else None,
    )

    try:
        session.add(item)
        await session.flush()
        await record_audit_event(
            session,
            actor_user_id=actor.id,
            actor_username=actor.username,
            actor_role=actor.role,
            action=audit_action,
            resource_type="evidence",
            resource_id=str(evidence_id),
            request_id=request_id,
            result=audit_result,
            metadata={
                "storage_bucket": uploaded.bucket,
                "storage_key": uploaded.key,
                "object_version_id": uploaded.version_id,
                "file_size_bytes": file_size,
                "sha256_hex": sha256_hex,
                "blake3_hex": blake3_hex,
                "retention_mode": lock_meta.retention_mode,
                "retain_until_utc": item.retain_until_utc.isoformat()
                if item.retain_until_utc
                else None,
                "legal_hold_status": lock_meta.legal_hold_status,
                "verification_detail": lock_reason,
            },
        )
        await session.commit()
    except Exception:
        await session.rollback()
        # CRITICAL: Do NOT delete the uploaded object (it is COMPLIANCE-locked).
        # Log structured reconciliation alert so workers/operators can recover the manifest.
        logger.error(
            "evidence_db_commit_failed_reconciliation_required",
            evidence_id=str(evidence_id),
            storage_bucket=uploaded.bucket,
            storage_key=uploaded.key,
            object_version_id=uploaded.version_id,
            sha256_hex=sha256_hex,
            blake3_hex=blake3_hex,
            request_id=request_id,
        )
        raise

    if not lock_ok:
        raise IntegrityVerificationError(
            f"Evidence uploaded but quarantined due to failed protection check ({lock_reason})."
        )

    return item
