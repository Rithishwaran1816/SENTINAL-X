# Development Roadmap — Sentinel X

> **Status:** Updated at Milestone 0.9.0 Completion

## Milestones

### Milestone 0.1 — Project Initiation & Scope
- **Status:** Completed.

### Milestone 0.2 — System Architecture
- **Status:** Completed and approved.
- **Key Outputs:** Modular-monolith design, Next.js BFF + FastAPI + PostgreSQL + Redis + SeaweedFS (candidate), dual-hash integrity, fail-closed auth, and 6 Architecture Decision Records.

### Milestone 0.3 — Repository Foundation and Documentation
- **Status:** Completed.
- **Scope:** Git initialization (`main`), modular-monolith directory tree, `.gitignore`, `.env.example`, foundational docs, and 6 completed Architecture Decision Records.

### Milestone 0.4 & 0.5 (0.5.8 / 0.5.9) — Workspace, Dependency & Security Readiness
- **Status:** Completed.
- **Key Outputs:** Linux-native WSL2 workspace, Python `3.14.4` (`.venv` + `uv 0.14.0` + `pyproject.toml` + `uv.lock`), Node.js `26.15.1` (`frontend/package.json` + `frontend/package-lock.json`), `pip-audit` & `npm audit` clean (0 known vulnerabilities), Docker non-root access verified, and [DEPENDENCY_INVENTORY.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/DEPENDENCY_INVENTORY.md).

### Milestone 0.6 — Infrastructure Foundation & Object Lock PoC
- **Status:** Completed (SeaweedFS IAM placement caveat documented).
- **Key Outputs:** [infra/docker-compose.yml](file:///home/rithishwaran/Projects/Sentinal-X/infra/docker-compose.yml) with PostgreSQL `18.7-alpine` (least-privilege `sentinel_x_migrator` / `sentinel_x_app` roles + `audit` schema `INSERT`/`SELECT`-only enforcement), Redis `8.12.2-alpine` (auth + AOF/RDB), SeaweedFS `4.59` (`sentinel-evidence-vault` & `sentinel-forensic-scratch`), all 7 Object Lock PoC tests executed ([OBJECT_LOCK_POC.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/OBJECT_LOCK_POC.md)), and [INFRASTRUCTURE_PLAN.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/INFRASTRUCTURE_PLAN.md) / [INFRASTRUCTURE_SETUP.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/INFRASTRUCTURE_SETUP.md).

### Milestone 0.6.9 – 0.7.2 — Security Closure, Advanced IAM, Hardening & Retention Policy
- **Status:** Completed.
- **Key Outputs:**
  - **0.6.9:** Initial infrastructure security review ([INFRASTRUCTURE_SECURITY_REVIEW.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/INFRASTRUCTURE_SECURITY_REVIEW.md)).
  - **0.7.0:** Source-code & isolated live verification confirming SeaweedFS `4.59` enforces granular Object Lock IAM actions without `Admin` ([ADVANCED_IAM_OBJECT_LOCK_REVIEW.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/ADVANCED_IAM_OBJECT_LOCK_REVIEW.md)).
  - **0.7.1:** Least-privilege `sentinel-forensics-ro` and dedicated `sentinel-retention` identities, `0600`/`0640` secret permissions, PostgreSQL default `PUBLIC` `EXECUTE` revocation, SeaweedFS volume cap `-max=10` → `-max=32`, and [RETENTION_SERVICE_SECURITY_DESIGN.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/RETENTION_SERVICE_SECURITY_DESIGN.md) ([MILESTONE_0_7_1_IMPLEMENTATION_REPORT.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/MILESTONE_0_7_1_IMPLEMENTATION_REPORT.md)).
  - **0.7.2:** Ratified and applied **`COMPLIANCE`, `365 Days`** default retention on `sentinel-evidence-vault` (open-source SeaweedFS only) with verified persistence and IAM enforcement ([MILESTONE_0_7_2_RETENTION_POLICY_REPORT.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/MILESTONE_0_7_2_RETENTION_POLICY_REPORT.md)).

### Milestone 0.8.0 — Backend Foundation & Evidence Ingestion
- **Status:** Completed (`22/22` unit & live integration tests passing; [MILESTONE_0_8_0_IMPLEMENTATION_REPORT.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/MILESTONE_0_8_0_IMPLEMENTATION_REPORT.md)).
- **Key Outputs:** FastAPI modular monolith (`/health`, `/ready`, `/api/v1`), fail-closed Pydantic v2 settings, SQLAlchemy 2.x async + Alembic (`0001_initial_foundation`), append-only `audit.audit_events` with `UPDATE`/`DELETE`/`TRUNCATE` triggers, Argon2id + JWT auth & deny-by-default RBAC, streaming SHA-256 + BLAKE3 evidence ingestion verifying `COMPLIANCE` 365-day retention, isolated `sentinel-retention` service boundary, and Redis idempotent worker foundation.

### Milestone 0.8.1 — Backend QA, GitHub Sync & Reliability Hardening
- **Status:** Completed ([MILESTONE_0_8_1_QA_REPORT.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/MILESTONE_0_8_1_QA_REPORT.md)).
- **Key Outputs:** Verified official `origin` (`0/0` vs `origin/main` after `git fetch`), `ruff check backend` (`0` errors), `mypy` (`0` errors in 38 files), `ruff format --check` (`43` files formatted), expanded suite to `28/28` passing (including failure-injection, extended JWT claims, multi-chunk hashing, and Redis DLQ retry tests), and verified all 6 containers, 5 volumes, and protected PoC objects intact.

### Milestone 0.9.0 — Case Management & Forensic Intelligence Foundation
- **Status:** Completed (`35/35` unit, integration & security tests passing; [MILESTONE_0_9_0_IMPLEMENTATION_REPORT.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/MILESTONE_0_9_0_IMPLEMENTATION_REPORT.md)).
- **Key Outputs:** Alembic migration `0002_case_management` (`public.cases`, `public.case_investigators`, `public.case_evidence` with partial unique active-pair index and `RESTRICT` FK to independent evidence, append-only `audit.custody_events` with `UPDATE`/`DELETE`/`TRUNCATE` triggers), explicit validated case lifecycle transitions, deny-by-default case-level authorisation (non-disclosure `404`), case-context integrity verification, and full RBAC/IDOR/custody test suite.

### Milestone 1.0.0+ — Next Implementation Phases
*(Planned — awaiting approval)*

1. **Backend Core & Database Foundations**:
   - FastAPI skeleton, core config, fail-closed auth middleware, PostgreSQL Alembic migrations, tamper-evident audit logging foundation.
2. **Evidence, Custody & Integrity Modules**:
   - Independent evidence registry, server-side SHA-256 & BLAKE3 hashing, custody tracking, storage abstraction (addressing SeaweedFS `s3.json` IAM retention-placement scoping).
3. **Cases, Workers & Forensic Engine**:
   - Case management, Redis-coordinated background workers, read-only forensic processing pipeline.
4. **Frontend / BFF & Integration**:
   - Next.js BFF and React/TypeScript UI, end-to-end integration, security and integrity verification testing.

## Dependencies

- SeaweedFS adoption depends on passing the Object Lock PoC.
- Application implementation depends on Milestone 0.3 sign-off; all six Architecture Decision Records (`docs/adr/ADR-001` through `ADR-006`) have been documented and reviewed against the approved Milestone 0.2 baseline.
