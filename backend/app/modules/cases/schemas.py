"""Pydantic schemas for case management, investigator assignments, evidence links, and custody."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from backend.app.modules.cases.models import CaseCategory, CaseStatus


class CaseCreateRequest(BaseModel):
    case_reference: str = Field(
        min_length=3, max_length=64, pattern=r"^[A-Za-z0-9._-]+$"
    )
    title: str = Field(min_length=3, max_length=255)
    description: str = Field(default="", max_length=4000)
    category: CaseCategory = CaseCategory.OTHER


class CaseUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=255)
    description: str | None = Field(default=None, max_length=4000)
    category: CaseCategory | None = None


class CaseStatusUpdateRequest(BaseModel):
    status: CaseStatus
    reason: str = Field(min_length=5, max_length=512)


class CaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_reference: str
    title: str
    description: str
    category: str
    status: str
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None


class CaseListResponse(BaseModel):
    items: list[CaseResponse]
    total: int


class InvestigatorAssignRequest(BaseModel):
    user_id: UUID
    reason: str = Field(
        default="Assigned to investigation case.", min_length=3, max_length=512
    )


class InvestigatorResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    case_id: UUID
    user_id: UUID
    username: str
    role: str
    assigned_by_user_id: UUID
    assigned_at: datetime


class InvestigatorListResponse(BaseModel):
    items: list[InvestigatorResponse]
    total: int


class CaseEvidenceAssociateRequest(BaseModel):
    evidence_id: UUID
    reason: str = Field(min_length=5, max_length=512)


class CaseEvidenceDetachRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=512)


class CaseEvidenceResponse(BaseModel):
    id: UUID
    case_id: UUID
    evidence_id: UUID
    display_filename: str
    mime_type: str
    file_size_bytes: int
    sha256_hex: str
    blake3_hex: str
    object_version_id: str | None
    retention_mode: str | None
    retain_until_utc: datetime | None
    legal_hold_status: str
    integrity_status: str
    association_status: str
    associated_by_user_id: UUID
    associated_at: datetime
    reason: str
    detached_at: datetime | None
    detached_by_user_id: UUID | None
    detach_reason: str | None


class CaseEvidenceListResponse(BaseModel):
    items: list[CaseEvidenceResponse]
    total: int


class CaseEvidenceIntegrityResponse(BaseModel):
    case_id: UUID
    evidence_id: UUID
    original_filename: str
    sha256_hex: str
    blake3_hex: str
    object_version_id: str | None
    retention_mode: str | None
    retain_until_utc: datetime | None
    legal_hold_status: str
    integrity_status: str
    storage_verified: bool
    verified_at: datetime


class CustodyEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    evidence_id: UUID | None
    case_id: UUID | None
    event_type: str
    actor_user_id: UUID | None
    actor_username: str
    actor_role: str
    reason: str | None
    request_id: str | None
    metadata_json: dict[str, Any]
    created_at: datetime


class CustodyEventListResponse(BaseModel):
    items: list[CustodyEventResponse]
    total: int
