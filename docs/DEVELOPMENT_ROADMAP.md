# Development Roadmap — Sentinel X

> **Status:** Foundational Documentation (Milestone 0.3)

## Milestones

### Milestone 0.1 — Project Initiation & Scope
- **Status:** Completed.

### Milestone 0.2 — System Architecture
- **Status:** Completed and approved.
- **Key Outputs:** Modular-monolith design, Next.js BFF + FastAPI + PostgreSQL + Redis + SeaweedFS (candidate), dual-hash integrity, fail-closed auth, and 6 Architecture Decision Records.

### Milestone 0.3 — Repository Foundation and Documentation
- **Status:** Current Milestone.
- **Scope:** Git initialization (`main`), modular-monolith directory tree, `.gitignore`, `.env.example`, 7 foundational docs, and 6 completed Architecture Decision Records. No application code or dependencies installed.
- **Verification Criteria:** Directory tree verified, docs and config validated, `git status` clean of unintended/secret files.

### Milestone 0.4+ — Subsequent Implementation Phases
*(Sequence and detailed scope to be executed only after Milestone 0.3 approval)*

1. **Infrastructure & Storage PoC**:
   - Local/containerized PostgreSQL and Redis setup.
   - **SeaweedFS Object Lock PoC** (must pass before finalizing SeaweedFS as production object storage).
2. **Backend Core & Database Foundations**:
   - FastAPI skeleton, core config, fail-closed auth middleware, PostgreSQL migrations, tamper-evident audit logging foundation.
3. **Evidence, Custody & Integrity Modules**:
   - Independent evidence registry, server-side SHA-256 & BLAKE3 hashing, custody tracking, storage abstraction.
4. **Cases, Workers & Forensic Engine**:
   - Case management, Redis-coordinated background workers, read-only forensic processing pipeline.
5. **Frontend / BFF & Integration**:
   - Next.js BFF and React/TypeScript UI, end-to-end integration, security and integrity verification testing.

## Dependencies

- SeaweedFS adoption depends on passing the Object Lock PoC.
- Application implementation depends on Milestone 0.3 sign-off; all six Architecture Decision Records (`docs/adr/ADR-001` through `ADR-006`) have been documented and reviewed against the approved Milestone 0.2 baseline.
