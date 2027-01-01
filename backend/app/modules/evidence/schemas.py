"""Pydantic schemas for evidence metadata, integrity, and retention views."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class EvidenceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    original_filename: str
    display_filename: str
    mime_type: str
    file_size_bytes: int
    sha256_hex: str
    blake3_hex: str
    storage_bucket: str
    storage_key: str
    object_version_id: str | None
    ingestion_status: str
    integrity_status: str
    retention_mode: str | None
    retain_until_utc: datetime | None
    legal_hold_status: str
    created_by_user_id: UUID | None
    created_at: datetime
    ingested_at: datetime | None


class EvidenceListResponse(BaseModel):
    items: list[EvidenceResponse]
    total: int


class EvidenceIntegrityResponse(BaseModel):
    evidence_id: UUID
    sha256_hex: str
    blake3_hex: str
    file_size_bytes: int
    object_version_id: str | None
    integrity_status: str
    storage_verified: bool


class EvidenceRetentionResponse(BaseModel):
    evidence_id: UUID
    storage_bucket: str
    storage_key: str
    object_version_id: str | None
    retention_mode: str | None
    retain_until_utc: datetime | None
    legal_hold_status: str
    source: str
