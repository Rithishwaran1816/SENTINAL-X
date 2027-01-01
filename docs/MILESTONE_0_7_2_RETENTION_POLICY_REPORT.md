# Milestone 0.7.2 — Evidence Retention Policy Ratification, Configuration & Verification Report

> **Milestone:** 0.7.2 — Evidence Retention Policy Ratification, Configuration & Verification  
> **Date:** 2027-01-01  
> **Workspace:** `/home/rithishwaran/Projects/Sentinal-X`  
> **Storage System:** Open-source `chrislusf/seaweedfs:4.59` (`30GB 4.59 60e76eee9 linux amd64`) — no paid Enterprise licensing introduced  
> **Status:** Complete (No commits or pushes performed)

---

## 1. Executive Summary & Policy Baseline

The project owner ratified the following **initial technical baseline** for `sentinel-evidence-vault`:

| Policy Setting | Value |
|---|---|
| Object Lock Mode | **`COMPLIANCE`** |
| Default Retention Duration | **`365 Days`** (one year) |
| Legal Hold | Independently supported (`PutObjectLegalHold` / `GetObjectLegalHold`) |
| Software Licensing | Open-source SeaweedFS `4.59` only |

> [!NOTE]
> This is an **initial technical baseline** for evidence storage immutability. It is **not** a declaration of legal, statutory, or regulatory compliance, nor does it by itself declare the system production-ready.

### Why `COMPLIANCE` and `365 Days`
- **`COMPLIANCE` mode** prevents **any** S3 identity—including `sentinel-admin` with `BypassGovernanceRetention=True`—from deleting a locked object version or shortening its retention period before expiry.
- **`365 Days`** provides a conservative, bounded one-year initial baseline ensuring newly ingested evidence cannot silently remain unlocked during ingestion or retention-service failures while keeping local/pilot storage exposure predictable.

---

## 2. Pre-Implementation Assessment

Verified directly before making any changes:
- `sentinel-evidence-vault` existed with `ObjectLockEnabled: Enabled`, `Versioning: Enabled`, and **no** `Rule.DefaultRetention`.
- All 6 containers were `healthy`; all 5 named volumes (`sentinel-x-postgres-data`, `sentinel-x-redis-data`, `sentinel-x-seaweedfs-{master,volume,filer}`) were intact.
- SeaweedFS `4.59` source code (`weed/s3api/s3api_object_handlers_put.go`, commit `60e76eee9`) confirmed `putVersionedObject` calls `s3a.applyBucketDefaultRetention(bucket, tempEntry)` automatically whenever a new object is uploaded without explicit retention headers—and never retroactively modifies existing objects.
- `PutObjectLockConfiguration` requires `PutBucketObjectLockConfiguration`, held only by `sentinel-admin` (neither `sentinel-app` nor `sentinel-retention` was granted `Admin` or `PutBucketObjectLockConfiguration`).

---

## 3. Applied Bucket Configuration

Applied via `sentinel-admin` (`PutObjectLockConfiguration`, `HTTP 200`):

```json
{
  "ObjectLockEnabled": "Enabled",
  "Rule": {
    "DefaultRetention": {
      "Mode": "COMPLIANCE",
      "Days": 365
    }
  }
}
```

**Consequence Documented:** Every new object version uploaded to `sentinel-evidence-vault` automatically receives `COMPLIANCE` retention for 365 days and **cannot be deleted or shortened for 365 days**, even by `sentinel-admin`.

---

## 4. Verification Results (`PASS` / `FAIL` / `NOT TESTED`)

Tested on one tiny newly uploaded object: `poc/m072-default-compliance-365d-verify.txt` (`VersionId=67095de808040184bf19e5fe01784ed7`, `54 bytes`, uploaded by `sentinel-app` **with no Object Lock headers**). This object will intentionally remain retained under `COMPLIANCE` until `2028-01-01 11:35:25+00:00` as living proof of the active policy.

### A. Default Retention Application
| Test | Actual Result | Status |
|---|---|---|
| `PutObjectLockConfiguration` (`COMPLIANCE`, `365 Days`) | `HTTP 200` | **`PASS`** |
| `GetObjectLockConfiguration` read-back | `{'ObjectLockEnabled': 'Enabled', 'Rule': {'DefaultRetention': {'Mode': 'COMPLIANCE', 'Days': 365}}}` | **`PASS`** |
| Ordinary `PutObject` by `sentinel-app` (no lock headers) | `Mode=COMPLIANCE`, `RetainUntilDate=2028-01-01 11:35:25+00:00` (`365.00 days`), `LegalHold=OFF` | **`PASS`** |
| `GetObjectRetention` by `sentinel-forensics-ro` | `{'Mode': 'COMPLIANCE', 'RetainUntilDate': 2028-01-01 11:35:25+00:00}` | **`PASS`** |

### B. `sentinel-app` Restrictions (No Changes to IAM)
| Test | Actual Result | Status |
|---|---|---|
| `PutObjectRetention` (shorten to 30d) | `DENY (403, AccessDenied)` | **`PASS`** |
| `PutObjectLegalHold(OFF)` | `DENY (403, AccessDenied)` | **`PASS`** |
| `DeleteObject` (no bypass) | `DENY (403, AccessDenied)` | **`PASS`** |
| `DeleteObject` (`BypassGovernanceRetention=True`) | `DENY (403, AccessDenied)` | **`PASS`** |
| `PutObjectLockConfiguration` | `DENY (403, AccessDenied)` | **`PASS`** |

### C. `sentinel-retention` Boundaries (No Changes to IAM)
| Test | Actual Result | Status |
|---|---|---|
| `GetObjectLockConfiguration` | `ALLOW (200)` | **`PASS`** |
| `GetObjectRetention` | `ALLOW (200)` | **`PASS`** |
| `GetObjectLegalHold` (before any hold ever set) | `DENY (404, NoSuchObjectLegalHold)` *(expected S3 404, not IAM deny; succeeded after hold was set)* | **`PASS`** |
| `PutObjectRetention` (shorten to 30d on `COMPLIANCE`) | `DENY (403, AccessDenied)` | **`PASS`** |
| `PutObjectLegalHold(ON)` | `ALLOW (200)` | **`PASS`** |
| `PutObjectLegalHold(OFF)` | `ALLOW (200)` | **`PASS`** |
| `DeleteObject` (no bypass / `BypassGovernanceRetention=True`) | `DENY (403, AccessDenied)` | **`PASS`** |
| `PutObjectLockConfiguration` | `DENY (403, AccessDenied)` | **`PASS`** |

### D. `sentinel-forensics-ro` Boundaries (No Changes to IAM)
| Test | Actual Result | Status |
|---|---|---|
| `HeadObject` | `ALLOW (200)` | **`PASS`** |
| `GetObjectRetention` / `GetObjectLegalHold` / `GetObjectLockConfiguration` | `ALLOW (200)` | **`PASS`** |
| `PutObjectRetention` (shorten to 30d) | `DENY (403, AccessDenied)` | **`PASS`** |
| `PutObjectLegalHold(ON)` | `DENY (403, AccessDenied)` | **`PASS`** |
| `DeleteObject` (no bypass / `BypassGovernanceRetention=True`) | `DENY (403, AccessDenied)` | **`PASS`** |

### E. `sentinel-admin` `COMPLIANCE` Enforcement & Persistence
| Test | Actual Result | Status |
|---|---|---|
| `sentinel-admin` `DeleteObject` (`BypassGovernanceRetention=True`) | `DENY (403, AccessDenied)` | **`PASS`** |
| `sentinel-admin` `PutObjectRetention` (shorten to 30d) | `DENY (403, AccessDenied)` | **`PASS`** |
| Existing `poc/comp-test.txt` unchanged | `Mode=COMPLIANCE Until=2026-12-31 15:02:23+00:00 Hold=OFF` | **`PASS`** |
| Existing `poc/hold-test.txt` unchanged | `Mode=None Until=None Hold=ON` | **`PASS`** |
| Post-restart `seaweedfs-s3`: `GetObjectLockConfiguration` | `{'ObjectLockEnabled': 'Enabled', 'Rule': {'DefaultRetention': {'Mode': 'COMPLIANCE', 'Days': 365}}}` | **`PASS`** |
| Post-restart `seaweedfs-s3`: `poc/m072-default-compliance-365d-verify.txt` | `Mode=COMPLIANCE Until=2028-01-01 11:35:25+00:00 Hold=OFF` | **`PASS`** |
| Post-restart all 6 containers healthy | All 6 `healthy` | **`PASS`** |

### IAM Permissions Before & After
**Unchanged.** No IAM identity permissions or credentials were modified in Milestone 0.7.2.

### Secret Permissions & Volumes
- `.env`: `0600`; `infra/seaweedfs/secrets/s3.json`: `0600`; `infra/redis/secrets/redis.conf`: `0640`.
- All 5 named Docker volumes preserved intact: `sentinel-x-postgres-data`, `sentinel-x-redis-data`, `sentinel-x-seaweedfs-{master,volume,filer}`.

---

## 5. Security Limitations & Operational Implications

1. **Symmetric `PutObjectLegalHold`:** Granting `PutObjectLegalHold` to `sentinel-retention` permits both `ON` and `OFF`. That permission alone **does not implement dual control**; the retention service layer must enforce separate authorization and mandatory audit logging before issuing `OFF`.
2. **Storage Growth & Irreversibility:** Every object version uploaded to `sentinel-evidence-vault` consumes storage for at least 365 days. Never upload large unvalidated temporary artifacts into `sentinel-evidence-vault` (use `sentinel-forensic-scratch` for scratch/derived outputs).
3. **Host/Volume Bypass:** Object Lock does **not** protect against privileged host access to Docker volumes or direct access to internal SeaweedFS filer port `8888`.
4. **Operational Recovery:** Consistent backup/restore must capture `sentinel-x-seaweedfs-{master,volume,filer}` together while stopped (per [INFRASTRUCTURE_SETUP.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/INFRASTRUCTURE_SETUP.md)).
5. **Not Yet Implemented:** Internal SeaweedFS TLS/mTLS (`security.toml`), backend retention service, PostgreSQL application/audit tables, dual-control legal-hold release workflow, and automated hash re-verification jobs.

---

## 6. Files Created & Modified in Milestone 0.7.2

- **Created:** `docs/MILESTONE_0_7_2_RETENTION_POLICY_REPORT.md`
- **Modified:**
  - `docs/OBJECT_LOCK_POC.md`
  - `docs/RETENTION_SERVICE_SECURITY_DESIGN.md`
  - `docs/INFRASTRUCTURE_SECURITY_REVIEW.md`
  - `docs/INFRASTRUCTURE_SETUP.md`
  - `docs/DEVELOPMENT_ROADMAP.md`
- **Unchanged (verified):** `infra/docker-compose.yml`, `infra/seaweedfs/secrets/s3.json`, `infra/seaweedfs/s3.example.json`, `infra/redis/secrets/redis.conf`, `infra/postgres/init/01-roles.sh`, `.env`.

---

## 7. Proposed Implementation Plan — Milestone 0.8.0 (Backend Foundation & Evidence Ingestion Architecture)

*(Proposed plan only — not yet implemented.)*

1. **FastAPI Backend Foundation:**
   - Structured modular-monolith package layout under `backend/app/` (`core/`, `api/`, `modules/auth/`, `modules/evidence/`, `modules/retention/`, `modules/audit/`, `modules/cases/`, `workers/`).
   - Pydantic v2 settings loaded from environment with fail-closed validation (reject startup on missing/weak secrets or wrong DB role).
   - Health (`/health/live`, `/health/ready`) and structured JSON logging with secret redaction.
2. **PostgreSQL Integration & Alembic Migrations:**
   - Async SQLAlchemy 2.x + `psycopg`/asyncpg engine using `sentinel_x_app` at runtime; Alembic migrations configured separately to run strictly with `sentinel_x_migrator`.
   - Initial schema migration covering `public` metadata tables and `audit` append-only tables.
3. **Append-Only Audit Records:**
   - `audit.custody_events` and `audit.security_events` owned by `sentinel_x_migrator`; `sentinel_x_app` holds `SELECT, INSERT` only.
   - `BEFORE UPDATE OR DELETE OR TRUNCATE` triggers raising exceptions as defense-in-depth.
   - Optional hash-chained `prev_event_hash` / `event_hash` for tamper detection.
4. **Authentication & Authorization Boundaries:**
   - Fail-closed auth middleware (ADR-006), explicit RBAC roles, strict separation between application runtime credentials (`sentinel-app`) and retention-service credentials (`sentinel-retention`).
5. **Evidence Metadata Model:**
   - Independent `evidence_items` table (not owned by cases) storing `evidence_id`, `bucket`, `object_key`, `version_id`, `byte_size`, `sha256_hex`, `blake3_hex`, `retention_mode`, `retain_until_utc`, `legal_hold_status`, and `protection_status` (`STAGING`, `UPLOADED`, `VERIFIED`, `QUARANTINED`).
6. **Evidence Ingestion & Cryptographic Integrity:**
   - Streaming server-side SHA-256 + BLAKE3 computation during upload (never trusting client hashes).
   - Reject empty/oversized payloads, upload to `sentinel-evidence-vault` via `sentinel-app` (no lock headers), inheriting `COMPLIANCE` 365-day default retention automatically.
7. **Isolated Retention-Service Integration:**
   - Narrowly scoped internal service boundary holding `sentinel-retention` credentials.
   - Verifies/extends retention, manages legal hold (`ON` / dual-control `OFF`), verifies state via `GetObjectRetention` / `GetObjectLegalHold`, and logs every action to `audit`.
8. **Background Worker Architecture:**
   - Redis-coordinated workers for async verification, periodic dual-hash integrity re-checks, and read-only forensic processing reading from `sentinel-evidence-vault` (`sentinel-forensics-ro`) and writing derived artifacts solely to `sentinel-forensic-scratch`.
9. **API Security & Validation:**
   - Strict request schemas, upload size limits, content-type validation, rate limiting, CORS restrictions, and safe error responses (no stack traces or internal S3/DB details leaked).
10. **Automated Testing:**
    - Unit tests for dual hashing, policy validation, and RBAC checks.
    - Integration tests against live PostgreSQL, Redis, and SeaweedFS verifying end-to-end ingestion, `COMPLIANCE` retention read-back, append-only audit trigger rejections, and least-privilege denials.
