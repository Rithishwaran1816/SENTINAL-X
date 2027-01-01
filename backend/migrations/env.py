"""Alembic migration environment — always uses MIGRATION_DATABASE_URL (`sentinel_x_migrator`)."""

from __future__ import annotations

import os
from logging.config import fileConfig

from alembic import context
from dotenv import load_dotenv
from sqlalchemy import engine_from_config, pool

from backend.app.core.config import DEFAULT_ENV_FILE
from backend.app.core.database import Base
from backend.app.modules.audit.models import AuditEvent  # noqa: F401
from backend.app.modules.cases.models import (  # noqa: F401
    Case,
    CaseEvidence,
    CaseInvestigator,
    CustodyEvent,
)
from backend.app.modules.evidence.models import EvidenceItem  # noqa: F401
from backend.app.modules.iam.models import User  # noqa: F401

load_dotenv(DEFAULT_ENV_FILE, override=False)

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _migration_url() -> str:
    url = os.environ.get("MIGRATION_DATABASE_URL") or config.get_main_option(
        "sqlalchemy.url"
    )
    if not url:
        raise RuntimeError(
            "MIGRATION_DATABASE_URL must be set (using role sentinel_x_migrator) to run Alembic migrations."
        )
    if "sentinel_x_app" in url.lower():
        raise RuntimeError(
            "Alembic migrations must not run as runtime role sentinel_x_app."
        )
    return url


def run_migrations_offline() -> None:
    context.configure(
        url=_migration_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        include_schemas=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    cfg_section = config.get_section(config.config_ini_section, {})
    cfg_section["sqlalchemy.url"] = _migration_url()
    connectable = engine_from_config(
        cfg_section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_schemas=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
