"""Case management tables (`public`) and append-only `audit.custody_events`.

Revision ID: 0002_case_management
Revises: 0001_initial_foundation
Create Date: 2027-01-01 11:58:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_case_management"
down_revision: str | None = "0001_initial_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. public.cases
    op.create_table(
        "cases",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("case_reference", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column(
            "category", sa.String(length=64), nullable=False, server_default="other"
        ),
        sa.Column(
            "status", sa.String(length=32), nullable=False, server_default="OPEN"
        ),
        sa.Column(
            "created_by_user_id",
            sa.Uuid(),
            sa.ForeignKey("public.users.id", ondelete="RESTRICT"),
            nullable=False,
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
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('OPEN', 'IN_PROGRESS', 'UNDER_REVIEW', 'CLOSED')",
            name="ck_cases_status_valid",
        ),
        sa.CheckConstraint(
            "category IN ('incident', 'intrusion', 'malware', 'insider_threat', "
            "'forensic_examination', 'other')",
            name="ck_cases_category_valid",
        ),
        sa.UniqueConstraint("case_reference", name="uq_cases_case_reference"),
        schema="public",
    )
    op.create_index(
        "ix_public_cases_case_reference",
        "cases",
        ["case_reference"],
        unique=True,
        schema="public",
    )
    op.create_index("ix_public_cases_status", "cases", ["status"], schema="public")
    op.create_index(
        "ix_public_cases_created_at", "cases", ["created_at"], schema="public"
    )

    # 2. public.case_investigators
    op.create_table(
        "case_investigators",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "case_id",
            sa.Uuid(),
            sa.ForeignKey("public.cases.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            sa.Uuid(),
            sa.ForeignKey("public.users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "assigned_by_user_id",
            sa.Uuid(),
            sa.ForeignKey("public.users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "case_id", "user_id", name="uq_case_investigators_case_user"
        ),
        schema="public",
    )
    op.create_index(
        "ix_public_case_investigators_case_id",
        "case_investigators",
        ["case_id"],
        schema="public",
    )
    op.create_index(
        "ix_public_case_investigators_user_id",
        "case_investigators",
        ["user_id"],
        schema="public",
    )

    # 3. public.case_evidence (many-to-many; evidence remains independent, RESTRICT on delete)
    op.create_table(
        "case_evidence",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column(
            "case_id",
            sa.Uuid(),
            sa.ForeignKey("public.cases.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "evidence_id",
            sa.Uuid(),
            sa.ForeignKey("public.evidence_items.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "associated_by_user_id",
            sa.Uuid(),
            sa.ForeignKey("public.users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("reason", sa.String(length=512), nullable=False),
        sa.Column(
            "status", sa.String(length=16), nullable=False, server_default="ACTIVE"
        ),
        sa.Column(
            "associated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("detached_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "detached_by_user_id",
            sa.Uuid(),
            sa.ForeignKey("public.users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("detach_reason", sa.String(length=512), nullable=True),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'DETACHED')", name="ck_case_evidence_status_valid"
        ),
        schema="public",
    )
    op.create_index(
        "ix_public_case_evidence_case_id", "case_evidence", ["case_id"], schema="public"
    )
    op.create_index(
        "ix_public_case_evidence_evidence_id",
        "case_evidence",
        ["evidence_id"],
        schema="public",
    )
    op.create_index(
        "ix_public_case_evidence_status", "case_evidence", ["status"], schema="public"
    )
    op.create_index(
        "uq_case_evidence_active_pair",
        "case_evidence",
        ["case_id", "evidence_id"],
        unique=True,
        postgresql_where=sa.text("status = 'ACTIVE'"),
        schema="public",
    )

    # 4. audit.custody_events (append-only, reusing audit.prevent_audit_mutation())
    op.create_table(
        "custody_events",
        sa.Column("id", sa.Uuid(), primary_key=True, nullable=False),
        sa.Column("evidence_id", sa.Uuid(), nullable=True),
        sa.Column("case_id", sa.Uuid(), nullable=True),
        sa.Column("event_type", sa.String(length=64), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("actor_username", sa.String(length=128), nullable=False),
        sa.Column("actor_role", sa.String(length=64), nullable=False),
        sa.Column("reason", sa.String(length=512), nullable=True),
        sa.Column("request_id", sa.String(length=128), nullable=True),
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
        "ix_audit_custody_events_evidence_id",
        "custody_events",
        ["evidence_id"],
        schema="audit",
    )
    op.create_index(
        "ix_audit_custody_events_case_id", "custody_events", ["case_id"], schema="audit"
    )
    op.create_index(
        "ix_audit_custody_events_event_type",
        "custody_events",
        ["event_type"],
        schema="audit",
    )
    op.create_index(
        "ix_audit_custody_events_request_id",
        "custody_events",
        ["request_id"],
        schema="audit",
    )
    op.create_index(
        "ix_audit_custody_events_created_at",
        "custody_events",
        ["created_at"],
        schema="audit",
    )

    op.execute(
        """
        CREATE TRIGGER trg_custody_events_prevent_update_delete
        BEFORE UPDATE OR DELETE ON audit.custody_events
        FOR EACH ROW
        EXECUTE FUNCTION audit.prevent_audit_mutation();
        """
    )
    op.execute(
        """
        CREATE TRIGGER trg_custody_events_prevent_truncate
        BEFORE TRUNCATE ON audit.custody_events
        FOR EACH STATEMENT
        EXECUTE FUNCTION audit.prevent_audit_mutation();
        """
    )
    op.execute("REVOKE ALL ON TABLE audit.custody_events FROM PUBLIC;")
    op.execute(
        "REVOKE UPDATE, DELETE, TRUNCATE ON TABLE audit.custody_events FROM sentinel_x_app;"
    )
    op.execute("GRANT SELECT, INSERT ON TABLE audit.custody_events TO sentinel_x_app;")


def downgrade() -> None:
    op.execute(
        "DROP TRIGGER IF EXISTS trg_custody_events_prevent_truncate ON audit.custody_events;"
    )
    op.execute(
        "DROP TRIGGER IF EXISTS trg_custody_events_prevent_update_delete ON audit.custody_events;"
    )
    op.drop_table("custody_events", schema="audit")
    op.drop_table("case_evidence", schema="public")
    op.drop_table("case_investigators", schema="public")
    op.drop_table("cases", schema="public")
