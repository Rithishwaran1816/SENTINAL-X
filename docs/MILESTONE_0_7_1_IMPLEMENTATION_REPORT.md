# Milestone 0.7.1 — Least-Privilege Infrastructure Hardening Implementation Report

> **Milestone:** 0.7.1 — Complete Least-Privilege Infrastructure Hardening  
> **Date:** 2027-01-01  
> **Workspace:** `/home/rithishwaran/Projects/Sentinal-X`  
> **Branch:** `main` (uncommitted; no commits or pushes performed)  
> **Backup Location (outside Git):** `/home/rithishwaran/.local/state/sentinel-x-backups/0.7.1-20270101T112741Z` (`0700` dir, `0600` files)

---

## 1. Executive Summary

All approved, safe, reversible infrastructure hardening tasks for Milestone 0.7.1 are **implemented and experimentally verified** against the live stack (`127.0.0.1:8333`, `postgres:18.7-alpine`, `redis:8.12.2-alpine`, `chrislusf/seaweedfs:4.59`).

| Workstream | Status |
|---|---|
| Pre-implementation safety check & out-of-repo backups | `VERIFIED COMPLETE` |
| SeaweedFS least-privilege IAM (`sentinel-app`, `sentinel-forensics-ro`, `sentinel-retention`) | `VERIFIED COMPLETE` |
| Secret file permissions (`.env` `0600`, `s3.json` `0600`, `redis.conf` `0640`) | `VERIFIED COMPLETE` |
| PostgreSQL default function `EXECUTE` revoke from `PUBLIC` (live + `01-roles.sh`) | `VERIFIED COMPLETE` |
| SeaweedFS volume capacity adjustment (`-max=10` → `-max=32`, volumes preserved) | `VERIFIED COMPLETE` |
| Documentation corrections & `RETENTION_SERVICE_SECURITY_DESIGN.md` | `VERIFIED COMPLETE` |
| Bucket-level default retention policy on `sentinel-evidence-vault` | `REQUIRES APPROVAL` (no retention mode/duration approved in docs) |
| Internal SeaweedFS TLS/mTLS & production host hardening | `NOT IMPLEMENTED` (production-phase task) |
| Backend retention service implementation | `NOT IMPLEMENTED` (out of scope for Milestone 0.7.1) |

---

## 2. Implemented Changes

1. **SeaweedFS IAM (`infra/seaweedfs/secrets/s3.json` & `infra/seaweedfs/s3.example.json`):**
   - Preserved existing credentials for `sentinel-admin`, `sentinel-app`, and `sentinel-forensics-ro`.
   - Verified `sentinel-app` remains strictly non-admin (`Read`, `Write`, `List`, `Tagging` only).
   - Added read-only Object Lock inspection actions to `sentinel-forensics-ro` (`GetObjectRetention`, `GetObjectLegalHold`, `GetBucketObjectLockConfiguration`).
   - Created dedicated **`sentinel-retention`** identity with cryptographically random credentials (never printed) scoped exclusively to `sentinel-evidence-vault`: `List`, `GetObjectRetention`, `PutObjectRetention`, `GetObjectLegalHold`, `PutObjectLegalHold`, `GetBucketObjectLockConfiguration` (**no `Admin`, no `Read`, no `Write`, no `Delete`, no `BypassGovernanceRetention`, no `PutObjectLockConfiguration`**).
2. **Secret Permissions:**
   - `.env`: `0600` (`rithishwaran:rithishwaran`)
   - `infra/seaweedfs/secrets/s3.json`: `0600` (`rithishwaran:rithishwaran`; container `seaweed` is UID `1000`, GID `1000`)
   - `infra/redis/secrets/redis.conf`: `0640` (`rithishwaran:rithishwaran`; container `redis` is UID `999`, GID `1000` — verified clean restart with `0640`).
3. **PostgreSQL Hardening (live DB + `infra/postgres/init/01-roles.sh`):**
   - Executed: `ALTER DEFAULT PRIVILEGES FOR ROLE sentinel_x_migrator REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;`
   - Added the same statement to `infra/postgres/init/01-roles.sh` for reproducible future bootstraps.
4. **SeaweedFS Volume Capacity (`infra/docker-compose.yml`):**
   - Raised `seaweedfs-volume` `-max=10` → `-max=32`.
   - Recreated only the `seaweedfs-volume` container (`--no-deps`), preserving `sentinel-x-seaweedfs-volume` intact.
   - Live `/vol/status` confirmed: `Free: 22, Max: 32` (host disk has `949.4G` free / `1%` used; `/data` uses `108K`).
5. **Documentation Updates:**
   - Updated [OBJECT_LOCK_POC.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/OBJECT_LOCK_POC.md)
   - Updated [INFRASTRUCTURE_SECURITY_REVIEW.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/INFRASTRUCTURE_SECURITY_REVIEW.md)
   - Updated [INFRASTRUCTURE_SETUP.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/INFRASTRUCTURE_SETUP.md)
   - Updated [EVIDENCE_INTEGRITY.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/EVIDENCE_INTEGRITY.md)
   - Created [RETENTION_SERVICE_SECURITY_DESIGN.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/RETENTION_SERVICE_SECURITY_DESIGN.md)
   - Created this report: [MILESTONE_0_7_1_IMPLEMENTATION_REPORT.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/MILESTONE_0_7_1_IMPLEMENTATION_REPORT.md)

---

## 3. Live IAM Identity Matrix (`127.0.0.1:8333` / `sentinel-evidence-vault`)

Tested on disposable object `poc/m071-iam-validation.txt` (`VersionId=67095e2739076ba756a7f138c3e4988b`, cleaned up by `sentinel-admin` with `BypassGovernanceRetention=True` at end of test). Existing protected PoC objects were untouched.

| Operation | `sentinel-app` | `sentinel-forensics-ro` | `sentinel-retention` | `sentinel-admin` |
|---|---|---|---|---|
| `HeadObject` | `ALLOW (200)` | `ALLOW (200)` | `DENY (403)` | `ALLOW (200)` |
| `GetBucketVersioning` | `ALLOW (200)` | `ALLOW (200)` | `DENY (403, AccessDenied)` | `ALLOW (200)` |
| `ListObjectVersions` | `ALLOW (200)` | `ALLOW (200)` | `ALLOW (200)` | `ALLOW (200)` |
| `GetObjectLockConfiguration` | `DENY (403, AccessDenied)` | `ALLOW (200)` | `ALLOW (200)` | `ALLOW (200)` |
| `PutObjectRetention` (`GOVERNANCE`) | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` | **`ALLOW (200)`** | `ALLOW (200)` |
| `GetObjectRetention` | `DENY (403, AccessDenied)` | `ALLOW (200)` | `ALLOW (200)` | `ALLOW (200)` |
| `PutObjectLegalHold` (`ON`) | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` | **`ALLOW (200)`** | `ALLOW (200)` |
| `GetObjectLegalHold` | `DENY (403, AccessDenied)` | `ALLOW (200)` | `ALLOW (200)` | `ALLOW (200)` |
| `PutObjectLegalHold` (`OFF`) | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` | **`ALLOW (200)`** | `ALLOW (200)` |
| `DeleteObject` (no bypass) | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` |
| `DeleteObject` (`BypassGovernanceRetention=True`) | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` | **`ALLOW (204)`** |

**Additional Verified Denials:**
- `sentinel-retention` `PutObject`: `DENY (403, AccessDenied)`
- `sentinel-retention` `DeleteBucket`: `DENY (403, AccessDenied)`
- `sentinel-retention` `PutObjectLockConfiguration`: `DENY (403, AccessDenied)`
- `sentinel-retention` `ListObjectsV2(sentinel-forensic-scratch)`: `DENY (403, AccessDenied)`
- `sentinel-app` `PutObject` with `ObjectLockMode="GOVERNANCE"`: `DENY (403, AccessDenied)`

**Protected PoC Object Regression:**
- `poc/comp-test.txt`: `Mode=COMPLIANCE`, `Hold=OFF`, `VersionId=6709efc5abea5440bb8e805b21f67cfe` (intact)
- `poc/hold-test.txt`: `Mode=None`, `Hold=ON`, `VersionId=6709efc5a84ce325622cec4a8c6847c8` (intact)

---

## 4. Object Lock Default Retention Status (`REQUIRES APPROVAL`)

Live inspection of `sentinel-evidence-vault`:
- `ObjectLockEnabled`: `Enabled`
- `Versioning`: `Enabled`
- `Rule.DefaultRetention`: **Not configured**

No default retention duration or mode (`GOVERNANCE` vs. `COMPLIANCE`, `Days` vs. `Years`) was approved in project documentation, so **no default retention rule was applied**.

**Decision Needed:** Ratify the exact default retention mode and minimum period for `sentinel-evidence-vault` before production evidence ingestion begins.

---

## 5. PostgreSQL Hardening Results (`VERIFIED COMPLETE`)

- `pg_default_acl` now includes: `sentinel_x_migrator | <all> | f | {sentinel_x_migrator=X/sentinel_x_migrator}` (default `PUBLIC` `EXECUTE` revoked).
- Existing `public` (`arwd`) and `audit` (`ar`, append-only `SELECT, INSERT`) default table privileges preserved unchanged.
- Role memberships (`pg_auth_members`) for `sentinel*` roles: `0`.
- Live DDL tests as `sentinel_x_app` (`CREATE TABLE audit.m071_denied`, `CREATE TABLE public.m071_denied`, `CREATE FUNCTION public.m071_denied()`): all **denied (`permission denied`)**.

---

## 6. Docker, Volumes & Secret Hygiene (`VERIFIED COMPLETE`)

- All 6 containers healthy: `sentinel-x-postgres`, `sentinel-x-redis`, `sentinel-x-seaweedfs-master`, `sentinel-x-seaweedfs-volume`, `sentinel-x-seaweedfs-filer`, `sentinel-x-seaweedfs-s3`.
- All 5 named volumes intact: `sentinel-x-postgres-data`, `sentinel-x-redis-data`, `sentinel-x-seaweedfs-filer`, `sentinel-x-seaweedfs-master`, `sentinel-x-seaweedfs-volume`.
- SeaweedFS `/vol/status`: `Free: 22`, `Max: 32`.
- All secret files Git-ignored (`git check-ignore -v`), none tracked (`git ls-files`), and zero secret values found in `git diff`.

---

## 7. Remaining Limitations & Next Milestone Recommendation

- **Remaining Limitations:**
  - `sentinel-evidence-vault` does not yet have a `DefaultRetention` rule (`REQUIRES APPROVAL`).
  - `PutObjectLegalHold` allows both `ON` and `OFF`; dual-control approval must be enforced in the retention service layer.
  - Internal SeaweedFS traffic lacks TLS/mTLS (`security.toml`) in local dev.
- **Recommended Next Milestone (0.8.0):**
  - Ratify default retention policy on `sentinel-evidence-vault`, then begin backend foundation & Alembic migrations (including append-only `audit` tables with `BEFORE UPDATE OR DELETE OR TRUNCATE` triggers) and the core evidence-ingestion + isolated retention-service module.
