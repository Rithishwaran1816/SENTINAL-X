"""Failure-injection, extended JWT claim validation, multi-chunk hashing, and Redis DLQ tests."""

from __future__ import annotations

import hashlib
import io
import uuid
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import jwt
import pytest
from blake3 import blake3
from fastapi import UploadFile
from pydantic import SecretStr
from starlette.datastructures import Headers

from backend.app.core.config import Settings
from backend.app.core.errors import (
    AuthenticationError,
    IntegrityVerificationError,
    StorageError,
)
from backend.app.core.security import Role, decode_access_token
from backend.app.modules.evidence.ingestion import (
    compute_dual_hashes_streaming,
    ingest_evidence,
)
from backend.app.modules.evidence.storage import ObjectLockMetadata, UploadedObjectInfo
from backend.app.modules.iam.models import User
from backend.workers.handlers import process_job
from backend.workers.jobs import JobEnvelope, JobState, JobType, RedisJobQueue


def _settings(**overrides) -> Settings:
    base = {
        "app_env": "test",
        "auth_fail_closed": True,
        "auth_secret": SecretStr("x9K2mP7qR4tV8wZ1bN5cD3fH6jL0sA9e"),
        "database_url": SecretStr(
            "postgresql+psycopg://sentinel_x_app:pw@127.0.0.1:5432/sentinel_x"
        ),
        "redis_url": SecretStr("redis://127.0.0.1:6379/0"),
        "object_storage_lock_enabled": True,
        "evidence_stream_chunk_bytes": 4096,
        "evidence_max_upload_bytes": 10 * 1024 * 1024,
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)


def _actor() -> User:
    return User(
        id=uuid.uuid4(),
        username="fi_tester",
        password_hash="not-used",
        role=Role.INVESTIGATOR.value,
        is_active=True,
    )


def _upload(name: str, data: bytes, content_type: str = "text/plain") -> UploadFile:
    return UploadFile(
        file=io.BytesIO(data),
        filename=name,
        headers=Headers({"content-type": content_type}),
    )


def test_jwt_rejects_wrong_issuer_audience_and_signature() -> None:
    s = _settings()
    now = datetime.now(UTC)
    base_claims = {
        "sub": str(uuid.uuid4()),
        "username": "alice",
        "role": "analyst",
        "iss": s.auth_issuer,
        "aud": s.auth_audience,
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=5)).timestamp()),
    }

    bad_iss = jwt.encode(
        {**base_claims, "iss": "evil-issuer"},
        s.auth_secret.get_secret_value(),
        algorithm="HS256",
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(bad_iss, s)

    bad_aud = jwt.encode(
        {**base_claims, "aud": "wrong-audience"},
        s.auth_secret.get_secret_value(),
        algorithm="HS256",
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(bad_aud, s)

    bad_sig = jwt.encode(
        base_claims, "another-secret-key-at-least-32-chars!!", algorithm="HS256"
    )
    with pytest.raises(AuthenticationError):
        decode_access_token(bad_sig, s)


def test_multichunk_streaming_hash_accuracy() -> None:
    # 256 KiB payload across 64 x 4 KiB chunks
    payload = (b"SENTINEL-X-FORENSIC-BLOCK-012345" * 128) * 64
    out = io.BytesIO()
    size, sha, b3 = compute_dual_hashes_streaming(
        io.BytesIO(payload), out, chunk_bytes=4096, max_bytes=len(payload)
    )
    assert size == len(payload)
    assert sha == hashlib.sha256(payload).hexdigest()
    assert b3 == blake3(payload).hexdigest()


@pytest.mark.asyncio
async def test_failure_during_s3_upload_aborts_without_db_commit() -> None:
    session = AsyncMock()
    storage = MagicMock()
    storage.upload_fileobj.side_effect = StorageError("simulated S3 upload failure")

    with pytest.raises(StorageError):
        await ingest_evidence(
            session=session,
            storage=storage,
            upload=_upload("s3-fail.txt", b"payload"),
            actor=_actor(),
            settings=_settings(),
            request_id="req-fi-1",
        )
    session.commit.assert_not_awaited()
    session.add.assert_not_called()


@pytest.mark.asyncio
async def test_failure_lock_verification_quarantines_and_never_deletes() -> None:
    session = AsyncMock()
    session.add = MagicMock()
    storage = MagicMock()
    storage.upload_fileobj.return_value = UploadedObjectInfo(
        bucket="sentinel-evidence-vault",
        key="evidence/test/original",
        version_id="v-123",
        etag='"etag"',
    )
    # Wrong retention mode (`GOVERNANCE` instead of `COMPLIANCE`)
    storage.head_object_lock.return_value = ObjectLockMetadata(
        version_id="v-123",
        content_length=7,
        retention_mode="GOVERNANCE",
        retain_until_utc=datetime.now(UTC) + timedelta(days=365),
        legal_hold_status="OFF",
    )

    with pytest.raises(IntegrityVerificationError, match="quarantined"):
        await ingest_evidence(
            session=session,
            storage=storage,
            upload=_upload("bad-lock.txt", b"payload"),
            actor=_actor(),
            settings=_settings(),
            request_id="req-fi-2",
        )

    # Confirm NO delete call was ever attempted on storage!
    storage.delete_object.assert_not_called()
    # Quarantined metadata + audit event were committed
    session.commit.assert_awaited_once()
    added_types = [type(call.args[0]).__name__ for call in session.add.call_args_list]
    assert "EvidenceItem" in added_types
    assert "AuditEvent" in added_types
    ev_item = session.add.call_args_list[0].args[0]
    assert ev_item.ingestion_status == "quarantined"
    assert ev_item.integrity_status == "failed"


@pytest.mark.asyncio
async def test_failure_db_commit_rolls_back_without_deleting_locked_object() -> None:
    session = AsyncMock()
    session.add = MagicMock()
    session.commit.side_effect = RuntimeError("simulated DB commit failure")
    storage = MagicMock()
    storage.upload_fileobj.return_value = UploadedObjectInfo(
        bucket="sentinel-evidence-vault",
        key="evidence/test/original",
        version_id="v-456",
        etag='"etag"',
    )
    storage.head_object_lock.return_value = ObjectLockMetadata(
        version_id="v-456",
        content_length=7,
        retention_mode="COMPLIANCE",
        retain_until_utc=datetime.now(UTC) + timedelta(days=365),
        legal_hold_status="OFF",
    )

    with pytest.raises(RuntimeError, match="simulated DB commit failure"):
        await ingest_evidence(
            session=session,
            storage=storage,
            upload=_upload("db-fail.txt", b"payload"),
            actor=_actor(),
            settings=_settings(),
            request_id="req-fi-3",
        )

    session.rollback.assert_awaited_once()
    # Ensure no S3 deletion was ever invoked on storage
    storage.delete_object.assert_not_called()


@pytest.mark.asyncio
async def test_redis_worker_retries_then_dead_letters() -> None:
    fake_redis = AsyncMock()
    queue = RedisJobQueue(fake_redis)
    storage = MagicMock()
    storage.head_object_lock.side_effect = StorageError("transient outage")

    job = JobEnvelope(
        job_type=JobType.RECONCILE_METADATA,
        payload={"storage_key": "evidence/test/original"},
        correlation_id="corr-retry",
        idempotency_key="idemp-retry",
        max_retries=1,
    )

    # First failure -> RETRYING
    state1 = await process_job(queue, job, storage=storage)
    assert state1 == JobState.RETRYING
    assert job.attempts == 1

    # Second failure -> exceeds max_retries -> FAILED & DLQ
    state2 = await process_job(queue, job, storage=storage)
    assert state2 == JobState.FAILED
    assert job.attempts == 2
    assert fake_redis.rpush.call_args_list[-1].args[0] == "sentinel:jobs:dlq"
