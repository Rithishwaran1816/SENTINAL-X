"""Unit tests for config fail-closed rules, auth/JWT/RBAC, validation, dual hashing, and retention policy."""

from __future__ import annotations

import hashlib
import io
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from blake3 import blake3
from pydantic import SecretStr
from pydantic import ValidationError as PydanticValidationError

from backend.app.core.config import Settings
from backend.app.core.errors import (
    AuthorizationError,
    PayloadTooLargeError,
    ValidationError,
)
from backend.app.core.security import (
    Role,
    create_access_token,
    decode_access_token,
    has_permission,
    hash_password,
    verify_password,
)
from backend.app.modules.evidence.ingestion import (
    compute_dual_hashes_streaming,
    verify_lock_metadata,
)
from backend.app.modules.evidence.storage import ObjectLockMetadata
from backend.app.modules.evidence.validation import (
    sanitize_filename,
    validate_mime_type,
)
from backend.app.modules.retention.service import LegalHoldReleaseRequest
from backend.workers.jobs import JobEnvelope, JobState, JobType


def _make_settings(**overrides) -> Settings:
    base = {
        "app_env": "test",
        "auth_fail_closed": True,
        "auth_secret": SecretStr("x9K2mP7qR4tV8wZ1bN5cD3fH6jL0sA9e"),
        "database_url": SecretStr(
            "postgresql+psycopg://sentinel_x_app:pw@127.0.0.1:5432/sentinel_x"
        ),
        "redis_url": SecretStr("redis://127.0.0.1:6379/0"),
        "object_storage_lock_enabled": True,
    }
    base.update(overrides)
    return Settings(_env_file=None, **base)


def test_settings_rejects_short_or_placeholder_secret() -> None:
    with pytest.raises(PydanticValidationError):
        _make_settings(auth_secret=SecretStr("short"))
    with pytest.raises(PydanticValidationError):
        _make_settings(
            auth_secret=SecretStr("CHANGE_ME_123456789012345678901234567890")
        )


def test_settings_rejects_admin_or_migrator_runtime_db_url() -> None:
    with pytest.raises(PydanticValidationError):
        _make_settings(
            database_url=SecretStr(
                "postgresql+psycopg://sentinel_x_admin:pw@127.0.0.1:5432/sentinel_x"
            )
        )
    with pytest.raises(PydanticValidationError):
        _make_settings(
            database_url=SecretStr(
                "postgresql+psycopg://sentinel_x_migrator:pw@127.0.0.1:5432/sentinel_x"
            )
        )


def test_settings_production_forbids_wildcard_cors_and_unlocked_storage() -> None:
    with pytest.raises(PydanticValidationError):
        _make_settings(app_env="production", cors_allowed_origins=["*"])
    with pytest.raises(PydanticValidationError):
        _make_settings(app_env="production", object_storage_lock_enabled=False)


def test_password_hashing_and_verification() -> None:
    h = hash_password("Str0ng!Passphrase#2027")
    assert verify_password("Str0ng!Passphrase#2027", h) is True
    assert verify_password("wrong-password", h) is False


def test_jwt_issue_verify_and_expiry() -> None:
    s = _make_settings()
    uid = uuid.uuid4()
    token, _ = create_access_token(
        user_id=uid, username="alice", role=Role.INVESTIGATOR, settings=s
    )
    payload = decode_access_token(token, s)
    assert payload["sub"] == str(uid)
    assert payload["role"] == "investigator"

    expired_token, _ = create_access_token(
        user_id=uid,
        username="alice",
        role=Role.INVESTIGATOR,
        settings=s,
        expires_delta=timedelta(seconds=-10),
    )
    with pytest.raises(Exception, match="expired"):
        decode_access_token(expired_token, s)


def test_rbac_deny_by_default() -> None:
    assert has_permission(Role.ANALYST, "evidence:read") is True
    assert has_permission(Role.ANALYST, "evidence:upload") is False
    assert has_permission(Role.ANALYST, "audit:read") is False
    assert has_permission(Role.AUDITOR, "audit:read") is True
    assert has_permission(Role.AUDITOR, "evidence:upload") is False
    assert has_permission("unknown_role", "evidence:read") is False


@pytest.mark.parametrize(
    "bad_name",
    [
        "",
        "   ",
        "../evil.bin",
        "../../etc/passwd",
        "/etc/passwd",
        "a\\..\\b.txt",
        "bad\x00name.txt",
    ],
)
def test_filename_traversal_rejected(bad_name: str) -> None:
    with pytest.raises(ValidationError):
        sanitize_filename(bad_name)


def test_filename_sanitization_valid() -> None:
    orig, disp = sanitize_filename("capture 2027 (final).pcap")
    assert orig == "capture 2027 (final).pcap"
    assert ".." not in disp and "/" not in disp and " " not in disp


def test_mime_validation() -> None:
    s = _make_settings()
    assert validate_mime_type("text/plain; charset=utf-8", s) == "text/plain"
    with pytest.raises(ValidationError):
        validate_mime_type("application/x-msdownload", s)


def test_streaming_dual_hash_correctness_and_limits() -> None:
    data = b"sentinel-x forensic sample payload " * 100
    expected_sha256 = hashlib.sha256(data).hexdigest()
    expected_blake3 = blake3(data).hexdigest()

    out = io.BytesIO()
    size, sha, b3 = compute_dual_hashes_streaming(
        io.BytesIO(data), out, chunk_bytes=4096, max_bytes=len(data) + 10
    )
    assert size == len(data)
    assert sha == expected_sha256
    assert b3 == expected_blake3
    assert out.read() == data

    with pytest.raises(ValidationError):
        compute_dual_hashes_streaming(
            io.BytesIO(b""), io.BytesIO(), chunk_bytes=4096, max_bytes=1024
        )

    with pytest.raises(PayloadTooLargeError):
        compute_dual_hashes_streaming(
            io.BytesIO(data), io.BytesIO(), chunk_bytes=4096, max_bytes=16
        )


def test_verify_lock_metadata() -> None:
    s = _make_settings()
    now = datetime.now(UTC)
    good = ObjectLockMetadata(
        version_id="v1",
        content_length=10,
        retention_mode="COMPLIANCE",
        retain_until_utc=now + timedelta(days=365),
        legal_hold_status="OFF",
    )
    assert verify_lock_metadata(good, upload_started_utc=now, settings=s) == (
        True,
        "verified",
    )

    wrong_mode = ObjectLockMetadata(
        "v1", 10, "GOVERNANCE", now + timedelta(days=365), "OFF"
    )
    ok, reason = verify_lock_metadata(wrong_mode, upload_started_utc=now, settings=s)
    assert ok is False and "unexpected_retention_mode" in reason

    short = ObjectLockMetadata("v1", 10, "COMPLIANCE", now + timedelta(days=30), "OFF")
    ok, reason = verify_lock_metadata(short, upload_started_utc=now, settings=s)
    assert ok is False and "insufficient_retention_days" in reason


def test_legal_hold_dual_control_validation() -> None:
    same_user = uuid.uuid4()
    other_user = uuid.uuid4()
    eid = uuid.uuid4()

    with pytest.raises(AuthorizationError):
        LegalHoldReleaseRequest(
            eid, "v1", same_user, same_user, "Approved case closure review"
        ).validate_dual_control()

    with pytest.raises(ValidationError):
        LegalHoldReleaseRequest(
            eid, "v1", same_user, other_user, "too short"
        ).validate_dual_control()

    LegalHoldReleaseRequest(
        eid, "v1", same_user, other_user, "Approved case closure review"
    ).validate_dual_control()


def test_job_envelope_roundtrip() -> None:
    env = JobEnvelope(
        job_type=JobType.RECONCILE_METADATA,
        payload={"storage_key": "evidence/test/original"},
        correlation_id="corr-1",
        idempotency_key="idemp-1",
    )
    restored = JobEnvelope.from_json(env.to_json())
    assert restored.job_id == env.job_id
    assert restored.job_type == JobType.RECONCILE_METADATA
    assert restored.state == JobState.PENDING
