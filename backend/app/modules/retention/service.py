"""Isolated Retention Service boundary using `sentinel-retention` credentials only.

IMPORTANT:
- `sentinel-retention` has NO Admin, NO Read, NO Write, NO Delete, and NO BypassGovernanceRetention.
- `PutObjectLegalHold` is symmetric (permits both ON and OFF). Therefore, IAM alone does NOT
  implement dual control. No HTTP endpoint exposes legal-hold release (`OFF`) until a separate
  two-person approval workflow (distinct requester and approver) is implemented and audited.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from backend.app.core.config import Settings
from backend.app.core.errors import AuthorizationError, StorageError, ValidationError


@dataclass(frozen=True)
class RetentionState:
    retention_mode: str | None
    retain_until_utc: datetime | None
    legal_hold_status: str


@dataclass(frozen=True)
class LegalHoldReleaseRequest:
    """Dual-control approval contract for releasing a legal hold (`OFF`)."""

    evidence_id: UUID
    version_id: str
    requested_by_user_id: UUID
    approved_by_user_id: UUID
    reason: str

    def validate_dual_control(self) -> None:
        if not self.reason or len(self.reason.strip()) < 10:
            raise ValidationError(
                "Legal hold release requires a documented reason (>= 10 chars)."
            )
        if self.requested_by_user_id == self.approved_by_user_id:
            raise AuthorizationError(
                "Dual-control violation: legal-hold requester and approver must be distinct identities."
            )


class IsolatedRetentionService:
    """Scoped boundary holding `sentinel-retention` credentials (never exposed to `sentinel-app`)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._bucket = settings.object_storage_bucket
        ak = settings.object_storage_retention_access_key.get_secret_value()
        sk = settings.object_storage_retention_secret_key.get_secret_value()
        self._configured = bool(ak and sk)
        self._client = (
            boto3.client(
                "s3",
                endpoint_url=settings.object_storage_endpoint,
                aws_access_key_id=ak,
                aws_secret_access_key=sk,
                region_name=settings.object_storage_region,
                config=Config(
                    signature_version="s3v4",
                    s3={"addressing_style": "path"},
                    connect_timeout=5,
                    read_timeout=15,
                    retries={"max_attempts": 2, "mode": "standard"},
                ),
            )
            if self._configured
            else None
        )

    @property
    def is_configured(self) -> bool:
        return self._configured

    def inspect_retention_and_hold(
        self, *, key: str, version_id: str | None = None
    ) -> RetentionState:
        """Inspect retention and legal-hold metadata using `sentinel-retention`."""
        if self._client is None:
            raise StorageError("Retention service credentials are not configured.")

        mode: str | None = None
        until: datetime | None = None
        try:
            if version_id:
                r = self._client.get_object_retention(
                    Bucket=self._bucket, Key=key, VersionId=version_id
                )
            else:
                r = self._client.get_object_retention(Bucket=self._bucket, Key=key)
            ret = r.get("Retention", {})
            mode = ret.get("Mode")
            until = ret.get("RetainUntilDate")
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code not in (
                "NoSuchObjectLockConfiguration",
                "ObjectLockConfigurationNotFoundError",
            ):
                raise StorageError(
                    "Failed to inspect object retention metadata."
                ) from exc

        hold = "UNKNOWN"
        try:
            if version_id:
                h = self._client.get_object_legal_hold(
                    Bucket=self._bucket, Key=key, VersionId=version_id
                )
            else:
                h = self._client.get_object_legal_hold(Bucket=self._bucket, Key=key)
            status = h.get("LegalHold", {}).get("Status")
            hold = status if status in ("ON", "OFF") else "UNKNOWN"
        except ClientError as exc:
            code = exc.response.get("Error", {}).get("Code")
            if code == "NoSuchObjectLegalHold":
                hold = "OFF"
            else:
                raise StorageError(
                    "Failed to inspect object legal hold metadata."
                ) from exc

        return RetentionState(
            retention_mode=mode, retain_until_utc=until, legal_hold_status=hold
        )
