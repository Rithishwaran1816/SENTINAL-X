# ADR-003: Backend and Database

- **Status:** Approved (Milestone 0.2)
- **Date:** Milestone 0.2 Baseline

## Context

Sentinel X requires a strongly typed, asynchronous Python backend capable of high-throughput event ingestion, cryptographic verification, and structured API contracts, paired with ACID-compliant relational persistence and asynchronous background task coordination.

## Decision

Standardize on **FastAPI**, **Pydantic v2**, **SQLAlchemy 2.1**, **PostgreSQL 18**, **Psycopg 3.3**, and **Redis**:
- **FastAPI** and **Pydantic v2** provide strongly typed REST/BFF endpoints, strict DTO validation, async I/O, and OpenAPI contract generation.
- **SQLAlchemy 2.1** serves as the ORM/data-access layer, connecting to **PostgreSQL 18** via the **Psycopg 3.3** PostgreSQL driver.
- **PostgreSQL 18** stores transactional domain state (cases, evidence metadata, custody records, IAM, audit logs) managed via schema migrations (`backend/migrations/`).
- **Redis** coordinates background worker queues (`backend/workers/`) for long-running forensic, correlation, and reporting tasks.

## Consequences

- **Positive:** Modern async Python stack with end-to-end Pydantic v2 type validation, mature SQLAlchemy 2.1 + Psycopg 3.3 + PostgreSQL 18 transactional guarantees for custody and audit records, and clean separation between API request handling and Redis-coordinated worker execution.
- **Negative / Trade-offs:** Requires managing PostgreSQL 18 schema migrations, Psycopg 3.3 connection pooling, and Redis worker health/retry semantics in deployment.
