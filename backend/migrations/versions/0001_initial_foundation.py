"""Initial SENTINEL X foundation tables and append-only audit triggers.

Revision ID: 0001_initial_foundation
Revises:
Create Date: 2027-01-01 11:45:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_foundation"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. public.users
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("username", sa.String(length=128), nullable=False),
        sa.Column("password_hash", sa.String(length=512), nullable=False),
        sa.Column("role", sa.String(length=64), nullable=False),
        sa.Column(
            "is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "role IN ('analyst', 'investigator', 'forensics_engineer', 'auditor', 'admin')",
            name="ck_users_role_valid",
        ),
        sa.UniqueConstraint("username", name="uq_users_username"),
        schema="public",
    )
    op.create_index(
        "ix_public_users_username", "users", ["username"], unique=True, schema="public"
    )

    # 2. public.evidence_items (metadata only — never stores raw evidence bytes)
    op.create_table(
        "evidence_items",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("display_filename", sa.String(length=255), nullable=False),
        sa.Column("mime_type", sa.String(length=128), nullable=False),
        sa.Column("file_size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("sha256_hex", sa.String(length=64), nullable=False),
        sa.Column("blake3_hex", sa.String(length=64), nullable=False),
        sa.Column("storage_bucket", sa.String(length=128), nullable=False),
        sa.Column("storage_key", sa.String(length=512), nullable=False),
        sa.Column("object_version_id", sa.String(length=255), nullable=True),
        sa.Column(
            "ingestion_status",
            sa.String(length=32),
            nullable=False,
            server_default="staging",
        ),
        sa.Column(
            "integrity_status",
            sa.String(length=32),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("retention_mode", sa.String(length=32), nullable=True),
        sa.Column("retain_until_utc", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "legal_hold_status",
            sa.String(length=16),
            nullable=False,
            server_default="UNKNOWN",
        ),
        sa.Column(
            "created_by_user_id",
            sa.Uuid(),
            sa.ForeignKey("public.users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("request_id", sa.String(length=128), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("ingested_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("file_size_bytes >= 0", name="ck_evidence_size_nonnegative"),
        sa.CheckConstraint(
            "ingestion_status IN ('staging', 'uploaded', 'verified', 'quarantined', 'failed')",
            name="ck_evidence_ingestion_status",
        ),
        sa.CheckConstraint(
            "integrity_status IN ('pending', 'verified', 'failed', 'compromised')",
            name="ck_evidence_integrity_status",
        ),
        sa.CheckConstraint(
            "legal_hold_status IN ('ON', 'OFF', 'UNKNOWN')",
            name="ck_evidence_legal_hold_status",
        ),
        sa.UniqueConstraint("storage_key", name="uq_evidence_items_storage_key"),
        schema="public",
    )
    op.create_index(
        "ix_public_evidence_items_sha256_hex",
        "evidence_items",
        ["sha256_hex"],
        schema="public",
    )
    op.create_index(
        "ix_public_evidence_items_blake3_hex",
        "evidence_items",
        ["blake3_hex"],
        schema="public",
    )
    op.create_index(
        "ix_public_evidence_items_created_at",
        "evidence_items",
        ["created_at"],
        schema="public",
    )

    # 3. audit.audit_events (append-only)
    op.create_table(
        "audit_events",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("actor_username", sa.String(length=128), nullable=False),
        sa.Column("actor_role", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=128), nullable=False),
        sa.Column("resource_type", sa.String(length=64), nullable=False),
        sa.Column("resource_id", sa.String(length=128), nullable=True),
        sa.Column("request_id", sa.String(length=128), nullable=True),
        sa.Column("result", sa.String(length=32), nullable=False),
        sa.Column(
            "metadata_json",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        schema="audit",
    )
    op.create_index(
        "ix_audit_audit_events_actor_user_id",
        "audit_events",
        ["actor_user_id"],
        schema="audit",
    )
    op.create_index(
        "ix_audit_audit_events_action", "audit_events", ["action"], schema="audit"
    )
    op.create_index(
        "ix_audit_audit_events_resource_id",
        "audit_events",
        ["resource_id"],
        schema="audit",
    )
    op.create_index(
        "ix_audit_audit_events_request_id",
        "audit_events",
        ["request_id"],
        schema="audit",
    )
    op.create_index(
        "ix_audit_audit_events_created_at",
        "audit_events",
        ["created_at"],
        schema="audit",
    )

    # 4. Defense-in-depth append-only trigger on audit.audit_events
    op.execute(
        """
        CREATE OR REPLACE FUNCTION audit.prevent_audit_mutation()
        RETURNS trigger
        LANGUAGE plpgsql
        AS $$
        BEGIN
            RAISE EXCEPTION 'audit.audit_events is append-only: % operations are forbidden', TG_OP;
        END;
        $$;
        """
    )
    op.execute(
        """
        REVOKE ALL ON FUNCTION audit.prevent_audit_mutation() FROM PUBLIC;
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_audit_events_prevent_update_delete
        BEFORE UPDATE OR DELETE ON audit.audit_events
        FOR EACH ROW
        EXECUTE FUNCTION audit.prevent_audit_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_audit_events_prevent_truncate
        BEFORE TRUNCATE ON audit.audit_events
        FOR EACH STATEMENT
        EXECUTE FUNCTION audit.prevent_audit_mutation();
        """
    )

    # 5. Explicit least-privilege grants (belt-and-suspenders alongside default ACLs)
    op.execute("REVOKE ALL ON TABLE audit.audit_events FROM PUBLIC;")
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON TABLE audit.audit_events FROM sentinel_x_app;"
    )
    op.execute("GRANT SELECT, INSERT ON TABLE audit.audit_events TO sentinel_x_app;")


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_audit_events_prevent_truncate ON audit.audit_events;"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_audit_events_prevent_update_delete ON audit.audit_events;"
    )
    op.execute("DROP FUNCTION IF EXISTS audit.prevent_audit_mutation();")
    op.drop_table("audit_events", schema="audit")
    op.drop_table("evidence_items", schema="public")
    op.drop_table("users", schema="public")
