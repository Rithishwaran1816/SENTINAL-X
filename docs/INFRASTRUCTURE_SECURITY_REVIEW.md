# Infrastructure Security Review — Sentinel X

> **Milestone:** 0.6.9 — Infrastructure Security Closure and Object Lock IAM Review (Updated in 0.7.1)  
> **Review Date:** 2027-01-01  
> **Workspace:** `/home/rithishwaran/Projects/Sentinal-X`  
> **Status:** Updated with Milestone 0.7.0 Verified IAM Findings & Milestone 0.7.1 Hardening

---

## Executive Summary

The Milestone 0.6 local infrastructure stack (`postgres:18.7-alpine`, `redis:8.12.2-alpine`, and four `chrislusf/seaweedfs:4.59` containers) is **healthy, network-isolated, non-privileged, and free of tracked secrets**.

> [!IMPORTANT]
> **Correction from Milestone 0.6.9 → 0.7.0 / 0.7.1:** The initial Milestone 0.6.9 review assumed static `s3.json` could not grant granular Object Lock actions without `Admin`. **Milestone 0.7.0 experimentally disproved that assumption** on SeaweedFS `4.59` (`60e76eee9`). Dedicated actions (`GetObjectRetention`, `PutObjectRetention`, `GetObjectLegalHold`, `PutObjectLegalHold`, `GetBucketObjectLockConfiguration`, `BypassGovernanceRetention`) work independently without `Admin`. See [ADVANCED_IAM_OBJECT_LOCK_REVIEW.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/ADVANCED_IAM_OBJECT_LOCK_REVIEW.md).

In Milestone 0.7.1–0.7.2, the stack was hardened with:
- Least-privilege `sentinel-forensics-ro` (read-only Object Lock inspection) and dedicated `sentinel-retention` (no `Admin`, no `Write`, no `Delete`, no `BypassGovernanceRetention`).
- Ratified bucket-level default retention on `sentinel-evidence-vault`: **`COMPLIANCE`, `365 Days`** (Milestone 0.7.2, open-source SeaweedFS `4.59`).
- PostgreSQL default `PUBLIC` `EXECUTE` revocation on future functions created by `sentinel_x_migrator`.
- Restrictive secret file permissions (`.env` `0600`, `s3.json` `0600`, `redis.conf` `0640` for container GID `1000` compatibility).
- SeaweedFS volume cap adjustment from `-max=10` to `-max=32` (preserving the existing named volume).

This review clearly separates **Verified Capabilities**, **Unresolved Limitations**, and **Recommendations**.

---

## 1. SeaweedFS Object Lock IAM Investigation

### 1.1 Confirmed Static IAM Behavior (`chrislusf/seaweedfs:4.59`, Updated 0.7.1)

**Previous Milestone 0.6.9 assumption (retracted):** Based on outdated `weed s3 -h` help text, static `s3.json` was thought to support only 5 coarse verbs (`Admin`, `Read`, `Write`, `List`, `Tagging`).

**Corrected Milestone 0.7.0 verified reality (commit `60e76eee9`):** Static `s3.json` enforces dedicated, bucket-scoped Object Lock actions independently of `Admin`, `Read`, `Write`, and `BypassGovernanceRetention`. See [ADVANCED_IAM_OBJECT_LOCK_REVIEW.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/ADVANCED_IAM_OBJECT_LOCK_REVIEW.md) for source references and full isolated PoC test matrix.

**Current static identities (Milestone 0.7.1, credentials never printed):**
- `sentinel-admin`: `Admin`, `Read`, `Write`, `List`, `Tagging` (infrastructure administration only)
- `sentinel-app`: `Read`, `Write`, `List`, `Tagging` scoped to `sentinel-evidence-vault` and `sentinel-forensic-scratch` (no `Admin`, no lock mutations, no bypass)
- `sentinel-forensics-ro`: `Read`, `List`, `GetObjectRetention`, `GetObjectLegalHold`, `GetBucketObjectLockConfiguration` on `sentinel-evidence-vault`; `Read`, `Write`, `List` on `sentinel-forensic-scratch`
- `sentinel-retention`: `List`, `GetObjectRetention`, `PutObjectRetention`, `GetObjectLegalHold`, `PutObjectLegalHold`, `GetBucketObjectLockConfiguration` on `sentinel-evidence-vault` only (no `Admin`, no general `Write`, no `Delete`, no `BypassGovernanceRetention`)

**Verified live API results** (from Milestone 0.6.6 PoC and Milestone 0.6.9 non-mutating checks):

| Capability | `sentinel-admin` | `sentinel-app` | `sentinel-forensics-ro` | Verification |
|---|---|---|---|---|
| `put_object` with `GOVERNANCE` / `COMPLIANCE` / `LEGAL HOLD` | `ALLOWED` | `DENIED (AccessDenied)` | Not tested (`Write` denied) | Verified (0.6.6) |
| `put_object_retention` | `ALLOWED` (cannot shorten `COMPLIANCE`) | `DENIED (AccessDenied)` | `DENIED (AccessDenied)` | Verified (0.6.6 / 0.6.9) |
| `put_object_legal_hold` | `ALLOWED` | `DENIED (AccessDenied)` | `DENIED (AccessDenied)` | Verified (0.6.6 / 0.6.9) |
| `get_object_lock_configuration` | `ALLOWED` | `DENIED (AccessDenied)` | `DENIED (AccessDenied)` | Verified (0.6.9) |
| `get_object_retention` / `get_object_legal_hold` | `ALLOWED` | `DENIED (AccessDenied)` | `DENIED (AccessDenied)` | Verified (0.6.9) |
| `get_bucket_versioning` / `list_object_versions` | `ALLOWED` | `ALLOWED` | `ALLOWED` | Verified (0.6.9) |
| **`head_object` (returns `ObjectLockMode`, `ObjectLockRetainUntilDate`, `ObjectLockLegalHoldStatus`)** | `ALLOWED` | **`ALLOWED`** | **`ALLOWED`** | Verified (0.6.9) |

> **Key Discovery:** Even though `GetObjectRetention` and `GetObjectLegalHold` return `AccessDenied` for non-admin identities, `HeadObject` returns the active `ObjectLockMode`, `ObjectLockRetainUntilDate`, and `ObjectLockLegalHoldStatus` fields to both `sentinel-app` and `sentinel-forensics-ro`. This allows least-privilege verification without `Admin`.

### 1.2 Unresolved Limitations

1. **No granular Object Lock actions in static `s3.json`:** A static-`s3.json` identity cannot apply retention or legal hold without `Admin` (at minimum `Admin:sentinel-evidence-vault`).
2. **Advanced `-iam.config` is untested on SeaweedFS `4.59`:** Whether `-iam.config` actually separates `s3:PutObjectRetention` and `s3:PutObjectLegalHold` from `s3:BypassGovernanceRetention` and bucket deletion on `4.59` has **not** been verified.
3. **Host/volume-level immutability is outside S3 IAM:** Anyone with root access to Docker volumes (`sentinel-x-seaweedfs-*`) or internal SeaweedFS filer port `8888` bypasses S3 gateway checks.
4. **No TLS/mTLS on internal SeaweedFS gRPC/HTTP** in the local development Compose stack.

### 1.3 Evaluation of Architectural Options

| Option | Security Posture | Operational Complexity | Recommendation |
|---|---|---|---|
| **A. Dedicated evidence-ingestion identity** (holding `Admin:sentinel-evidence-vault` in static `s3.json`) | **Moderate risk.** Bucket-scoped `Admin` prevents cluster-wide admin abuse, and `COMPLIANCE` mode still blocks deletion, **but** bucket `Admin` still allows `BypassGovernanceRetention` and bucket-config changes. | Low | **Not sufficient alone** if exposed to the general API process. Acceptable only inside an isolated service (Option C). |
| **B. Dedicated retention-management identity** (separate from ingestion upload identity) | **Better separation of duties.** Ingestion uploads bytes with `Write:sentinel-evidence-vault` (no `Admin`); a separate lock-manager identity applies retention/legal hold. Still requires bucket-scoped `Admin` under static `s3.json`. | Medium | **Good building block** when combined with Option C and bucket-level default retention. |
| **C. Restricted trusted retention service** (isolated internal microservice/worker) | **Strongest practical control with SeaweedFS static `s3.json`.** Only this narrowly scoped service (no public endpoint, strict input validation, append-only audit logging, mutual auth) holds the retention-management credential (`Admin:sentinel-evidence-vault`). It cannot shorten `COMPLIANCE` retention and refuses arbitrary deletes. | Medium | **Recommended near-term architecture** (paired with **bucket-level default `COMPLIANCE` retention** so even a retention-service outage cannot leave new uploads unprotected). |
| **D. Alternative S3 WORM storage architecture** (e.g., AWS S3 Object Lock with native IAM, Ceph RGW, or validated enterprise S3) | **Strongest IAM granularity.** Native `s3:PutObjectRetention` / `s3:PutObjectLegalHold` without `Admin` or `s3:BypassGovernanceRetention`, plus stronger operational maturity/replication guarantees. | High (cost/ops) | **Recommended production fallback** if a dedicated SeaweedFS `-iam.config` PoC fails to separate Object Lock IAM actions from `Admin`. |

> **Do Not:** Never grant `Admin` (global or bucket-scoped) to `sentinel-app` or `sentinel-forensics-ro`.

---

## 2. Secure Evidence-Ingestion Workflow

This workflow assumes **Option C** (restricted trusted retention service) + **bucket-level default retention** (defense-in-depth), with server-side dual hashing (SHA-256 and BLAKE3).

### 2.1 End-to-End Steps

1. **Receive evidence**
   - Accept upload through authenticated, authorized API endpoint over TLS.
   - Generate server-assigned `evidence_id` (independent of cases).
   - Stream payload to isolated temporary staging (size-limited, validated).

2. **Calculate SHA-256 and BLAKE3 server-side**
   - Compute both digests independently while streaming.
   - Optionally record client-supplied hashes for comparison, never as truth.
   - Reject upload if payload is empty, exceeds policy limits, or fails pre-ingestion validation.

3. **Upload original evidence**
   - Upload using non-admin ingestion identity (`Write:sentinel-evidence-vault`, no `Admin`) to an immutable versioned key (e.g., `evidence/{evidence_id}/original`).
   - Capture returned `VersionId` and `ETag`.
   - Bucket versioning + default retention provide baseline protection immediately on write.

4. **Apply retention protection**
   - Invoke the **restricted trusted retention service** (internal authenticated call) with `{bucket, key, version_id, retention_mode, retain_until_utc, legal_hold}`.
   - The retention service applies explicit `COMPLIANCE` or `GOVERNANCE` retention (and `LEGAL HOLD` if required) and logs the action to the tamper-evident audit log.
   - Never pass retention/admin credentials to the general web API or forensic workers.

5. **Verify retention protection**
   - Read back the exact `VersionId` metadata via **`HeadObject`** (available to `sentinel-app` and `sentinel-forensics-ro`) and/or `GetObjectRetention` + `GetObjectLegalHold` (via the retention service).
   - Confirm:
     - `VersionId` matches step 3.
     - `ObjectLockMode` matches required policy (e.g., `COMPLIANCE`).
     - `ObjectLockRetainUntilDate` is `>=` required minimum UTC timestamp.
     - `ObjectLockLegalHoldStatus` is `ON` when legal hold is required.

6. **Record the trusted evidence manifest**
   - Persist metadata in PostgreSQL (`public` schema via `sentinel_x_app`) inside a database transaction:
     - `evidence_id`, `bucket`, `object_key`, `version_id`, `byte_size`
     - `sha256_hex`, `blake3_hex`, `hash_algorithm_versions`
     - `retention_mode`, `retain_until_utc`, `legal_hold_status`
     - `protection_status = VERIFIED`

7. **Record the custody event**
   - Insert an append-only row into `audit` schema (using `sentinel_x_app`, which has `SELECT, INSERT` only — no `UPDATE`, `DELETE`, or `TRUNCATE`).
   - Include `evidence_id`, `actor_id`, `actor_role`, UTC timestamp, action (`INGESTED_AND_LOCKED`), `version_id`, and verification outcome.

8. **Reject or quarantine if required protection cannot be established**
   - An evidence object must **never** transition to `ACTIVE / TRUSTED` unless steps 2–7 all succeed.
   - Record a `PROTECTION_FAILED` / `QUARANTINED` event in the audit log and block downstream forensic analysis and reporting.

### 2.2 Partial Failure Handling

| Failure Point | System State | Required Action |
|---|---|---|
| **Step 2 (Hashing fails)** | Nothing uploaded to vault. | Abort, delete staging file, return error to client, record failed-ingest event. |
| **Step 3 (Upload fails / network timeout)** | Possibly no object, or orphaned partial upload. | Abort manifest commit; retry with idempotent key check or mark upload failed; log incident. |
| **Step 4 (Retention service unavailable or returns error)** | Object exists in vault **without verified explicit lock** (may have default retention only). | **Do not mark evidence trusted.** Set state to `QUARANTINED` (or retry lock via durable outbox/queue). Alert operator. If bucket has no default lock and object is unverified, move/flag for operator remediation; never silently accept unlocked evidence. |
| **Step 5 (Verification mismatch or `AccessDenied`)** | Object exists, but retention/hold does not match policy. | Immediately mark `QUARANTINED` / `PROTECTION_FAILED`. Emit high-priority audit alert. Block forensic workers from using the object. |
| **Step 6 (PostgreSQL manifest write fails)** | Protected object exists in SeaweedFS; DB lacks manifest (**orphan locked object**). | Use idempotent retry / reconciliation job keying on `evidence_id` and `VersionId`. Never delete a `COMPLIANCE`-locked object; reconcile manifest from verified storage metadata + computed hashes. |
| **Step 7 (Audit custody insert fails)** | Manifest exists without custody event. | Roll back step 6 in the **same PostgreSQL transaction** so manifest + initial custody event succeed or fail atomically. |

---

## 3. PostgreSQL Security Review

Verified directly against live `sentinel-x-postgres` (`PostgreSQL 18.7 on x86_64-pc-linux-musl`).

### 3.1 Verified Role & Privilege State

| Check | Result | Status |
|---|---|---|
| `sentinel_x_admin` | `SUPERUSER`, `CREATEDB`, `CREATEROLE`, `REPLICATION`, `BYPASSRLS` (bootstrap only) | Expected |
| `sentinel_x_migrator` | `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOREPLICATION`, `NOBYPASSRLS` | **PASS** |
| `sentinel_x_app` | `NOSUPERUSER`, `NOCREATEDB`, `NOCREATEROLE`, `NOREPLICATION`, `NOBYPASSRLS` | **PASS** |
| Role memberships (`pg_auth_members`) | `0` rows (neither app nor migrator inherits elevated roles) | **PASS** |
| Database `sentinel_x` ACL | `PUBLIC` revoked; `migrator=Cc`, `app=c` (`CONNECT` only, no `CREATE`, no `TEMPORARY`) | **PASS** |
| Schema `public` | Owner: `sentinel_x_migrator`; `PUBLIC` revoked; `app=U` (`USAGE` only) | **PASS** |
| Schema `audit` | Owner: `sentinel_x_migrator`; `PUBLIC` revoked; `app=U` (`USAGE` only) | **PASS** |
| Default privileges (`public`) | Tables: `app=arwd` (`SELECT, INSERT, UPDATE, DELETE`); Sequences: `app=rU` | **PASS** |
| Default privileges (`audit`) | Tables: `app=ar` (`SELECT, INSERT` **only**); Sequences: `app=rU` | **PASS** |
| Existing tables in `public` / `audit` | `0` tables (pre-migration state) | Expected |
| Existing functions / `SECURITY DEFINER` | `0` functions in `public` or `audit` | **PASS** |
| Live DDL test as `sentinel_x_app` | `CREATE TABLE audit.sec_test`, `CREATE TABLE public.sec_test`, `CREATE SCHEMA sec_test_schema`, `CREATE FUNCTION public.sec_test_fn()` all **denied (`permission denied`)** | **PASS** |

### 3.2 Subtle Findings & Recommendations

1. **Default function `EXECUTE` privilege (subtle gap):** `pg_default_acl` currently has **no entry** for `defaclobjtype = 'f'`. In PostgreSQL, newly created functions grant `EXECUTE` to `PUBLIC` by default.
   - **Recommendation:** Add `ALTER DEFAULT PRIVILEGES FOR ROLE sentinel_x_migrator REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;` in the initial migration (or role bootstrap update) so any future `SECURITY DEFINER` function is never callable by `sentinel_x_app` unless explicitly granted.
2. **No `audit` tables or append-only triggers yet:** Defense-in-depth triggers (`BEFORE UPDATE OR DELETE OR TRUNCATE` raising an exception) must be added when audit tables are created in migrations.
3. **Runtime credential isolation:** Because `sentinel_x_migrator` owns both `public` and `audit`, runtime services must **never** receive `sentinel_x_migrator` or `sentinel_x_admin` credentials.
4. **Indirect mutation via `SECURITY DEFINER`:** None exist today. Policy: prohibit `SECURITY DEFINER` functions in `audit` except where reviewed, pinned with `SET search_path = pg_catalog, audit`, and granted strictly to the required role.

---

## 4. Docker and Secrets Hygiene Review

Verified directly against live Docker daemon and Git repository `/home/rithishwaran/Projects/Sentinal-X`.

### 4.1 Container Security & Port Bindings

| Container | Health | Privileged | `CapAdd` | Network | Host Port Bindings |
|---|---|---|---|---|---|
| `sentinel-x-postgres` | `healthy` | `false` | `[]` | `sentinel-x-internal` | `127.0.0.1:5432->5432/tcp` |
| `sentinel-x-redis` | `healthy` | `false` | `[]` | `sentinel-x-internal` | `127.0.0.1:6379->6379/tcp` |
| `sentinel-x-seaweedfs-master` | `healthy` | `false` | `[]` | `sentinel-x-internal` | **None** |
| `sentinel-x-seaweedfs-volume` | `healthy` | `false` | `[]` | `sentinel-x-internal` | **None** |
| `sentinel-x-seaweedfs-filer` | `healthy` | `false` | `[]` | `sentinel-x-internal` | **None** |
| `sentinel-x-seaweedfs-s3` | `healthy` | `false` | `[]` | `sentinel-x-internal` | `127.0.0.1:8333->8333/tcp` |

- **No public (`0.0.0.0`) host port bindings** were found.
- **No privileged containers** and **no added Linux capabilities** were found.
- All 6 services are **healthy**.

### 4.2 Persistent Volumes

- Verified all 5 named volumes exist on `local` driver and remain mounted:
  - `sentinel-x-postgres-data` → `/var/lib/postgresql`
  - `sentinel-x-redis-data` → `/data`
  - `sentinel-x-seaweedfs-master` → `/data`
  - `sentinel-x-seaweedfs-volume` → `/data`
  - `sentinel-x-seaweedfs-filer` → `/data`
- **Minor observation:** `sentinel-x-seaweedfs-s3` has an anonymous Docker volume attached at `/data` (created by the upstream image `VOLUME /data` directive). The S3 gateway is stateless and delegates data to the filer, so no evidence data is stored there, but it can be noted as minor hygiene cleanup in a future Compose update.

### 4.3 Secrets & Git Hygiene

| Check | Result | Status |
|---|---|---|
| `.env` ignored by `.gitignore` | Line 2: `.env` | **PASS** |
| `infra/.env` ignored by `.gitignore` | Line 2: `.env` | **PASS** |
| `infra/redis/secrets/redis.conf` ignored | Line 10: `secrets/` | **PASS** |
| `infra/seaweedfs/secrets/s3.json` ignored | Line 10: `secrets/` | **PASS** |
| Secret files tracked in Git | None (`git ls-files` clean) | **PASS** |
| Credential pattern scan across tracked files | No real secrets found | **PASS** |
| Template files (`infra/redis/redis.example.conf`, `infra/seaweedfs/s3.example.json`) | Placeholders only (`CHANGE_ME_*`) | **PASS** |
| Host file permissions | `.env`: `0600` (good); `redis.conf`: **`0644`**; `s3.json`: **`0644`** | **Minor finding** |

### 4.4 Hardening Recommendations

1. Tighten host permissions on `infra/redis/secrets/redis.conf` and `infra/seaweedfs/secrets/s3.json` from `0644` to `0600` (or `0640` if required by container UID) on shared hosts.
2. For production deployments, add `security_opt: ["no-new-privileges:true"]`, explicit `cap_drop: ["ALL"]` (re-adding only required caps for entrypoint privilege drop), and explicit non-root `user:` where supported.
3. For production SeaweedFS, enable internal gRPC/HTTP TLS (`security.toml`), restrict `-allowedOrigins`, and keep filer (`8888`), master (`9333`), and volume (`8080`) strictly unreachable from untrusted networks.
4. Keep `infra/seaweedfs/secrets/s3.json` scoped so `sentinel-app` never receives `Admin`.

---

## 5. Summary: Verified vs. Recommended vs. Unresolved

| Category | Item |
|---|---|
| **Verified** | All 6 containers healthy, non-privileged, loopback-only host bindings; 5 named volumes persistent; no tracked secrets; PostgreSQL least-privilege roles/ACLs/DDL denials; SeaweedFS `4.59` `HeadObject` exposes lock metadata to non-admin identities; static `s3.json` lacks granular Object Lock verbs. |
| **Recommended** | Adopt Option C (isolated trusted retention service + bucket-level default retention); revoke default `PUBLIC` `EXECUTE` on PostgreSQL functions; add append-only triggers when audit tables are created; tighten secret file permissions to `0600`/`0640`; enforce TLS/mTLS and `no-new-privileges` in production. |
| **Unresolved** | SeaweedFS `4.59` `-iam.config` fine-grained `s3:PutObjectRetention` / `s3:PutObjectLegalHold` behavior has **not** yet been PoC-tested; if `-iam.config` cannot separate Object Lock mutations from `Admin`/`BypassGovernanceRetention`, evaluate Option D (alternative S3 WORM storage) before production commitment. |
