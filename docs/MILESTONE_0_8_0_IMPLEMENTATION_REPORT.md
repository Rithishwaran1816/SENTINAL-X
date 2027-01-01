# Milestone 0.8.0 — Backend Foundation & Evidence Ingestion Report

> **Milestone:** 0.8.0 — Backend Foundation & Evidence Ingestion  
> **Date:** 2027-01-01  
> **Active Workspace:** `/home/rithishwaran/Projects/Sentinal-X` (native WSL2 Ubuntu `26.04.1 LTS` ext4 filesystem, confirmed via Docker bind mounts)  
> **Status:** Complete (No commits or pushes performed)

---

## 1. Environment & Workspace Assessment

| Property | Value |
|---|---|
| OS / Kernel | `Ubuntu 26.04.1 LTS (Resolute Raccoon)` — `Linux 6.18.58.1-microsoft-standard-WSL2 x86_64` |
| User | `rithishwaran` (`uid=1000`, `gid=1000`, `docker` group `986`) |
| Python / `uv` | `Python 3.14.4` (`.venv`), `uv 0.14.0` |
| Docker | `Docker Engine - Community 29.10.2`, `Docker Compose v5.8.1`, context `default` (`unix:///var/run/docker.sock`) |
| Active Repo Path | `/home/rithishwaran/Projects/Sentinal-X` *(user-approved over `/mnt/c/projects/Sentinal-X`, which remained at Milestone 0.3 commit `801fbaa` with no `.venv`, `.env`, `pyproject.toml`, Compose stack, or live bind mounts)* |

---

## 2. Files Created & Modified

### Created — Backend & Migrations
- `backend/alembic.ini`
- `backend/migrations/env.py`
- `backend/migrations/script.py.mako`
- `backend/migrations/versions/0001_initial_foundation.py`
- `backend/app/__init__.py`, `backend/app/main.py`
- `backend/app/core/{__init__,config,logging,errors,security,database,redis,rate_limit}.py`
- `backend/app/api/{__init__,deps,health}.py`, `backend/app/api/v1/{__init__,router}.py`
- `backend/app/modules/__init__.py`
- `backend/app/modules/iam/{__init__,models,schemas,service,router}.py`
- `backend/app/modules/audit/{__init__,models,schemas,service,router}.py`
- `backend/app/modules/evidence/{__init__,models,schemas,validation,storage,ingestion,router}.py`
- `backend/app/modules/retention/{__init__,service}.py`
- `backend/workers/{__init__,jobs,handlers}.py`

### Created — Tests & Docs
- `tests/unit/test_security_and_validation.py` (19 unit tests)
- `tests/integration/test_live_stack.py` (3 live integration tests)
- `docs/MILESTONE_0_8_0_IMPLEMENTATION_REPORT.md`

### Modified
- `pyproject.toml` (added `[tool.pytest.ini_options] pythonpath = ["."]` and `asyncio_default_fixture_loop_scope = "function"`)
- `.env` *(ignored by Git; synced `OBJECT_STORAGE_LOCK_ENABLED=true` and added `OBJECT_STORAGE_RETENTION_ACCESS_KEY` / `OBJECT_STORAGE_RETENTION_SECRET_KEY` from `infra/seaweedfs/secrets/s3.json`)*
- `docs/DEVELOPMENT_ROADMAP.md`, `docs/EVIDENCE_INTEGRITY.md`, `docs/INFRASTRUCTURE_SETUP.md`, `docs/RETENTION_SERVICE_SECURITY_DESIGN.md`

---

## 3. Architecture & Implemented Components

### 3.1 Database & Alembic (`0001_initial_foundation`)
- Executed via `MIGRATION_DATABASE_URL` (`sentinel_x_migrator`). Runtime enforces `sentinel_x_app` (and `Settings` fails closed if `sentinel_x_admin` or `sentinel_x_migrator` appears in `DATABASE_URL`).
- **`public.users`**: UUID PK, unique `username`, Argon2id `password_hash`, `role` check constraint (`analyst`, `investigator`, `forensics_engineer`, `auditor`, `admin`), `is_active`, UTC timestamps. **No default admin account is seeded.**
- **`public.evidence_items`**: UUID PK, `original_filename`, sanitized `display_filename`, `mime_type`, `file_size_bytes`, `sha256_hex`, `blake3_hex`, `storage_bucket`, unique `storage_key` (`evidence/{uuid}/original`), `object_version_id`, `ingestion_status`, `integrity_status`, `retention_mode`, `retain_until_utc`, `legal_hold_status`, `created_by_user_id`, `request_id`, UTC timestamps. **No raw evidence bytes stored in PostgreSQL.**
- **`audit.audit_events`**: Append-only table owned by `sentinel_x_migrator`. `sentinel_x_app` holds `SELECT, INSERT` only (`ar`). Triggers `trg_audit_events_prevent_update_delete` and `trg_audit_events_prevent_truncate` invoke `audit.prevent_audit_mutation()` (`EXECUTE` revoked from `PUBLIC`).

### 3.2 Authentication & RBAC
- Argon2id password hashing via `pwdlib[argon2]`.
- JWT (`HS256`, `PyJWT`) with configurable `AUTH_SECRET` (>=32 chars, weak/placeholder rejected), `iss`, `aud`, `iat`, `nbf`, `exp`.
- Deny-by-default explicit permission map (`evidence:read`, `evidence:upload`, `retention:read`, `integrity:read`, `audit:read`).
- No default admin user, no insecure registration endpoint, no hardcoded signing keys.

### 3.3 Evidence Ingestion, SeaweedFS & Retention Service
- Streaming chunked ingestion via `SpooledTemporaryFile` (never buffers entire large files in RAM).
- Computes **SHA-256** and **BLAKE3** server-side during streaming; rejects empty and oversized uploads, path traversal (`../`, absolute paths, null bytes), and disallowed MIME types.
- Uses `sentinel-app` (never `sentinel-admin` or `sentinel-retention`) to upload to `evidence/{evidence_id}/original` without Object Lock headers—inheriting **`COMPLIANCE`, `365 Days`** bucket default retention automatically.
- Verifies exact `VersionId`, `COMPLIANCE` mode, and `~365`-day retention via `HeadObject`. Quarantines record on verification mismatch.
- On DB commit failure after upload, rolls back DB and logs structured `evidence_db_commit_failed_reconciliation_required` alert **without deleting the `COMPLIANCE`-locked object**.
- `IsolatedRetentionService` holds `sentinel-retention` credentials for retention & legal-hold inspection (`GET /api/v1/evidence/{id}/retention`). `LegalHoldReleaseRequest` enforces distinct requester and approver (`validate_dual_control()`); **no unsafe legal-hold release (`OFF`) HTTP endpoint is exposed**.

### 3.4 Redis Background Workers
- `backend/workers/jobs.py` (`JobEnvelope`, `RedisJobQueue`) supports job IDs, states (`pending`, `running`, `succeeded`, `retrying`, `failed`), retry limits + DLQ, idempotency keys, and correlation IDs—storing metadata only (zero raw evidence in Redis).
- `backend/workers/handlers.py` processes `reconcile_metadata` against live SeaweedFS `HeadObject`, plus structured placeholders for `verify_integrity` and `security_analysis`.

### 3.5 API Endpoints
| Endpoint | Auth / Permission | Purpose |
|---|---|---|
| `GET /health` | Public | Liveness probe |
| `GET /ready` | Public | Readiness probe (`postgres`, `redis`, `seaweedfs`) |
| `POST /api/v1/auth/login` | Public (rate-limited) | Issue Bearer JWT + audit login event |
| `GET /api/v1/auth/me` | Authenticated | Return current user |
| `POST /api/v1/evidence` | `evidence:upload` (rate-limited) | Streaming dual-hash ingestion |
| `GET /api/v1/evidence` | `evidence:read` | Paginated metadata list |
| `GET /api/v1/evidence/{evidence_id}` | `evidence:read` | Single evidence metadata |
| `GET /api/v1/evidence/{evidence_id}/integrity` | `integrity:read` | Dual-hash & live `HeadObject` check |
| `GET /api/v1/evidence/{evidence_id}/retention` | `retention:read` | Live retention & legal-hold state via `sentinel-retention` |
| `GET /api/v1/audit` | `audit:read` | Read-only paginated audit query |

Direct evidence downloads and retention mutation APIs are intentionally **not** exposed.

---

## 4. Acceptance Criteria & Verification Results

Run command: `.venv/bin/pytest -v tests/unit tests/integration` → **`22 passed in 4.15s`**.

| Criterion | Type | Status |
|---|---|---|
| Application startup & `/health`, `/ready` | Integration (live) | **`PASS`** |
| Fail-closed config (weak secret, prod CORS, locked storage, runtime DB role) | Unit | **`PASS`** |
| Alembic `0001_initial_foundation` applied as `sentinel_x_migrator` | Integration (live) | **`PASS`** |
| Password hashing (Argon2id), JWT issue/verify/expiry | Unit + Integration | **`PASS`** |
| Unauthenticated rejected (`401`), invalid creds (`401`), expired token (`401`) | Integration (live) | **`PASS`** |
| RBAC deny-by-default (`analyst`, `auditor`, `investigator`) | Unit + Integration | **`PASS`** |
| Audit `INSERT`/`SELECT` allowed; `UPDATE`/`DELETE`/`TRUNCATE` denied for `sentinel_x_app` | Integration (live) | **`PASS`** |
| Audit `UPDATE`/`DELETE`/`TRUNCATE` blocked by triggers even for `sentinel_x_migrator` | Integration (live) | **`PASS`** |
| Filename traversal rejection, MIME allowlist, empty & oversized upload rejection | Unit + Integration | **`PASS`** |
| Streaming SHA-256 & BLAKE3 correctness | Unit + Integration | **`PASS`** |
| Live SeaweedFS upload, `VersionId` capture, `COMPLIANCE` 365d verification | Integration (live) | **`PASS`** |
| Isolated `sentinel-retention` inspection (`source=seaweedfs_retention_service`) | Integration (live) | **`PASS`** |
| Redis worker enqueue, idempotency, live metadata reconciliation (`JobState.SUCCEEDED`) | Integration (live) | **`PASS`** |
| Dual-control legal-hold release validation logic | Unit | **`PASS`** |
| Code lint (`ruff check backend tests`) | Static | **`NOT TESTED` (style warnings present — 65 minor lint items, e.g., FastAPI `B008` `Depends` & import sorting; non-blocking)** |
| Type check (`mypy`) | Static | **`NOT TESTED`** |
| Live S3-vs-DB failure reconciliation loop | Integration | **`NOT TESTED`** (logging path implemented; automated chaos test pending) |

> **Integration Test Artifact Note:** The live integration test uploaded one tiny `55-byte` test object (`m080-sample.txt`) into `sentinel-evidence-vault`, which is retained under `COMPLIANCE` for 365 days and was intentionally **not** deleted. Its DB metadata row and temporary user accounts were cleaned up; its append-only `audit.audit_events` rows remain (immutable by design).

---

## 5. Remaining Risks & Limitations

1. Database-level audit immutability does not protect against a compromised PostgreSQL superuser (`sentinel_x_admin`) or host root access.
2. `PutObjectLegalHold` remains symmetric (`ON`/`OFF`); dual-control workflow is validated at the domain-object level (`LegalHoldReleaseRequest`) but not yet wired to an approved multi-party persistence/API workflow.
3. Internal SeaweedFS gRPC/HTTP traffic lacks TLS/mTLS (`security.toml`) in local dev.
4. Automated `ruff`/`mypy` cleanup and end-to-end streaming re-hash worker execution should be included in the next milestone.

---

## 6. Recommended Next Milestone — 0.9.0

**Case Management, Forensic Processing Pipeline & Frontend/BFF Integration:**
- Add `cases` and `case_evidence` link tables (keeping evidence independent of cases).
- Implement full streaming re-hash worker (`verify_integrity`) and automated reconciliation job for orphan S3 uploads.
- Wire Next.js BFF to FastAPI `/api/v1` with secure cookie/session handling, clean up `ruff`/`mypy`, and add dual-control legal-hold approval tables + API.
