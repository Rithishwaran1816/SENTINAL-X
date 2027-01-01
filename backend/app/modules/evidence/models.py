"""SQLAlchemy model for independent evidence metadata (never stores raw bytes)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from backend.app.core.database import Base


class EvidenceItem(Base):
    """Authoritative evidence registry entry independent of investigative cases."""

    __tablename__ = "evidence_items"
    __table_args__ = (
        CheckConstraint("file_size_bytes >= 0", name="ck_evidence_size_nonnegative"),
        CheckConstraint(
            "ingestion_status IN ('staging', 'uploaded', 'verified', 'quarantined', 'failed')",
            name="ck_evidence_ingestion_status",
        ),
        CheckConstraint(
            "integrity_status IN ('pending', 'verified', 'failed', 'compromised')",
            name="ck_evidence_integrity_status",
        ),
        CheckConstraint(
            "legal_hold_status IN ('ON', 'OFF', 'UNKNOWN')",
            name="ck_evidence_legal_hold_status",
        ),
        {"schema": "public"},
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    original_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    display_filename: Mapped[str] = mapped_column(String(255), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    sha256_hex: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    blake3_hex: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    storage_bucket: Mapped[str] = mapped_column(String(128), nullable=False)
    storage_key: Mapped[str] = mapped_column(String(512), unique=True, nullable=False)
    object_version_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    ingestion_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="staging"
    )
    integrity_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="pending"
    )
    retention_mode: Mapped[str | None] = mapped_column(String(32), nullable=True)
    retain_until_utc: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    legal_hold_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="UNKNOWN"
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("public.users.id", ondelete="RESTRICT"), nullable=True
    )
    request_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(UTC),
        index=True,
    )
    ingested_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
