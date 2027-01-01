"""Least-privilege SeaweedFS S3 adapter using `sentinel-app` (never `sentinel-admin`)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import IO, Any

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from backend.app.core.config import Settings
from backend.app.core.errors import StorageError


@dataclass(frozen=True)
class UploadedObjectInfo:
    bucket: str
    key: str
    version_id: str | None
    etag: str | None


@dataclass(frozen=True)
class ObjectLockMetadata:
    version_id: str | None
    content_length: int | None
    retention_mode: str | None
    retain_until_utc: datetime | None
    legal_hold_status: str


class SeaweedFSStorageAdapter:
    """Thin S3 wrapper restricted strictly to ordinary `sentinel-app` capabilities."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.object_storage_endpoint,
            aws_access_key_id=settings.object_storage_access_key.get_secret_value(),
            aws_secret_access_key=settings.object_storage_secret_key.get_secret_value(),
            region_name=settings.object_storage_region,
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                connect_timeout=5,
                read_timeout=30,
                retries={"max_attempts": 2, "mode": "standard"},
            ),
        )

    @property
    def bucket(self) -> str:
        return self._settings.object_storage_bucket

    def upload_fileobj(
        self, fileobj: IO[bytes], *, key: str, content_type: str
    ) -> UploadedObjectInfo:
        """Stream upload without attaching Object Lock headers (bucket default applies)."""
        try:
            response = self._client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=fileobj,
                ContentType=content_type,
            )
        except ClientError as exc:
            raise StorageError("Failed to upload evidence object to storage.") from exc

        return UploadedObjectInfo(
            bucket=self.bucket,
            key=key,
            version_id=response.get("VersionId"),
            etag=response.get("ETag"),
        )

    def head_object_lock(
        self, *, key: str, version_id: str | None = None
    ) -> ObjectLockMetadata:
        """Verify Object Lock headers via `HeadObject` (permitted for `sentinel-app`)."""
        kwargs: dict[str, Any] = {"Bucket": self.bucket, "Key": key}
        if version_id:
            kwargs["VersionId"] = version_id
        try:
            resp = self._client.head_object(**kwargs)
        except ClientError as exc:
            raise StorageError("Failed to inspect uploaded evidence metadata.") from exc

        hold = resp.get("ObjectLockLegalHoldStatus")
        return ObjectLockMetadata(
            version_id=resp.get("VersionId"),
            content_length=resp.get("ContentLength"),
            retention_mode=resp.get("ObjectLockMode"),
            retain_until_utc=resp.get("ObjectLockRetainUntilDate"),
            legal_hold_status=hold if hold in ("ON", "OFF") else "UNKNOWN",
        )

    def check_ready(self) -> bool:
        try:
            self._client.get_bucket_versioning(Bucket=self.bucket)
            return True
        except ClientError, OSError:
            return False
