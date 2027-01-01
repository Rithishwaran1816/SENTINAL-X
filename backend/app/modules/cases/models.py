"""SQLAlchemy models for cases, investigator assignments, case-evidence links, and custody events."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.core.database import Base


class CaseStatus(StrEnum):
    """Explicit case lifecycle states."""

    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    UNDER_REVIEW = "UNDER_REVIEW"
    CLOSED = "CLOSED"


class CaseCategory(StrEnum):
    """Supported forensic case categories."""

    INCIDENT = "incident"
    INTRUSION = "intrusion"
    MALWARE = "malware"
    INSIDER_THREAT = "insider_threat"
    FORENSIC_EXAMINATION = "forensic_examination"
    OTHER = "other"


class CaseEvidenceStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DETACHED = "DETACHED"


# Validated explicit state-transition table (CLOSED is terminal in 0.9.0)
ALLOWED_CASE_TRANSITIONS: dict[CaseStatus, frozenset[CaseStatus]] = {
    CaseStatus.OPEN: frozenset({CaseStatus.IN_PROGRESS, CaseStatus.CLOSED}),
    CaseStatus.IN_PROGRESS: frozenset(
        {CaseStatus.UNDER_REVIEW, CaseStatus.OPEN, CaseStatus.CLOSED}
    ),
    CaseStatus.UNDER_REVIEW: frozenset({CaseStatus.IN_PROGRESS, CaseStatus.CLOSED}),
    CaseStatus.CLOSED: frozenset(),
}


def can_transition_status(current: str | CaseStatus, target: str | CaseStatus) -> bool:
    try:
        cur_s = current if isinstance(current, CaseStatus) else CaseStatus(current)
        tgt_s = target if isinstance(target, CaseStatus) else CaseStatus(target)
    except ValueError:
        return False
    return tgt_s in ALLOWED_CASE_TRANSITIONS.get(cur_s, frozenset())


class Case(Base):
    """Forensic investigation case — independent of underlying evidence storage."""

    __tablename__ = "cases"
    __table_args__ = (
        CheckConstraint(
            "status IN ('OPEN', 'IN_PROGRESS', 'UNDER_REVIEW', 'CLOSED')",
            name="ck_cases_status_valid",
        ),
        CheckConstraint(
            "category IN ('incident', 'intrusion', 'malware', 'insider_threat', "
            "'forensic_examination', 'other')",
            name="ck_cases_category_valid",
        ),
        {"schema": "public"},
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    case_reference: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[str] = mapped_column(
        String(64), nullable=False, default=CaseCategory.OTHER.value
    )
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=CaseStatus.OPEN.value, index=True
    )
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("public.users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        index=True,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
    )
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class CaseInvestigator(Base):
    """Authorised investigator assignment for a specific case."""

    __tablename__ = "case_investigators"
    __table_args__ = (
        UniqueConstraint("case_id", "user_id", name="uq_case_investigators_case_user"),
        {"schema": "public"},
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("public.cases.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("public.users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    assigned_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("public.users.id", ondelete="RESTRICT"), nullable=False
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )


class CaseEvidence(Base):
    """Many-to-many link between cases and independent evidence items."""

    __tablename__ = "case_evidence"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ACTIVE', 'DETACHED')", name="ck_case_evidence_status_valid"
        ),
        Index(
            "uq_case_evidence_active_pair",
            "case_id",
            "evidence_id",
            unique=True,
            postgresql_where=text("status = 'ACTIVE'"),
        ),
        {"schema": "public"},
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    case_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("public.cases.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    evidence_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("public.evidence_items.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    associated_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("public.users.id", ondelete="RESTRICT"), nullable=False
    )
    reason: Mapped[str] = mapped_column(String(512), nullable=False)
    status: Mapped[str] = mapped_column(
        String(16), nullable=False, default=CaseEvidenceStatus.ACTIVE.value, index=True
    )
    associated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC)
    )
    detached_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    detached_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("public.users.id", ondelete="RESTRICT"), nullable=True
    )
    detach_reason: Mapped[str | None] = mapped_column(String(512), nullable=True)


class CustodyEvent(Base):
    """Append-only chain-of-custody record stored in schema `audit`."""

    __tablename__ = "custody_events"
    __table_args__ = ({"schema": "audit"},)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    evidence_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, nullable=True, index=True
    )
    case_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True, index=True)
    event_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    actor_username: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str | None] = mapped_column(String(512), nullable=True)
    request_id: Mapped[str | None] = mapped_column(
        String(128), nullable=True, index=True
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        index=True,
    )
