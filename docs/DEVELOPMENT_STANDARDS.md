# Development Standards — Sentinel X

> **Status:** Foundational Documentation (Milestone 0.3)

## 1. Modular-Monolith & Coding Standards

- **Strict Module Isolation**: Domain modules under `backend/app/modules/` must **never** directly import another domain module's internal database models or private helper functions.
- **Explicit Boundaries**: Cross-module communication must go through public service contracts or domain events.
- **Type Safety**:
  - Frontend: Strict TypeScript (`strict: true`), no unvalidated `any` types at BFF boundaries.
  - Backend: Python type hints across all FastAPI routes, schemas, and service interfaces.
- **Read-Only Evidence Handling**: Forensic code must treat original evidence streams/objects as strictly immutable.

## 2. Testing Requirements

- **Unit Tests (`tests/unit/`)**: Domain logic, dual-hash verification, boundary enforcement, and fail-closed auth checks.
- **Integration Tests (`tests/integration/`)**: Database migrations, module contracts, Redis worker coordination, and object storage PoC/adapters.
- **End-to-End Tests (`tests/e2e/`)**: BFF-to-backend workflows, evidence ingestion-to-verification lifecycle.
- No feature is complete without automated tests covering both happy-path and failure/integrity-mismatch cases.

## 3. Documentation Practices

- Keep `docs/` synchronized with architectural or security changes.
- Any significant architectural decision or change to an approved Milestone 0.2 decision requires a new or updated ADR in `docs/adr/`.
- Never fabricate test results, operational status, or threat intelligence data.

## 4. Error Handling

- **Fail Closed**: Security, authentication, authorization, and integrity checks must fail closed on error or missing configuration.
- **Structured Errors**: Return consistent, non-leaking error responses at API/BFF boundaries; log detailed diagnostics server-side without exposing secrets or stack traces to clients.

## 5. Contribution & Git Conventions

- Never commit `.env`, credentials, keys, local database files, or build artifacts.
- Keep commits focused, atomic, and aligned with the active milestone.
- Run linters, type checks, and relevant test suites before proposing merges to `main`.
