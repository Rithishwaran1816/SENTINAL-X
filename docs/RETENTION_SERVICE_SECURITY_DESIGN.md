# Retention Service Security Design — Sentinel X

> **Milestone:** 0.7.1 — Least-Privilege Infrastructure Hardening  
> **Status:** Foundation Boundary Implemented in Milestone 0.8.0 (`backend/app/modules/retention/service.py`); dual-control legal-hold release endpoint intentionally not exposed yet.  
> **Related Docs:** [ADVANCED_IAM_OBJECT_LOCK_REVIEW.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/ADVANCED_IAM_OBJECT_LOCK_REVIEW.md) · [EVIDENCE_INTEGRITY.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/EVIDENCE_INTEGRITY.md)

---

## 1. Purpose

Define the strict security boundary separating ordinary application workflows from sensitive evidence retention and legal-hold operations on `sentinel-evidence-vault`.

**Architecture Pattern:** Combined **Option A** (SeaweedFS `4.59` granular least-privilege IAM, zero `Admin`) + **Option C** (isolated internal retention-service boundary).

```text
Application API (sentinel-app)
  └─> Controlled Evidence-Ingestion Workflow
        ├─ 1. Hash SHA-256 & BLAKE3 server-side
        ├─ 2. Upload object (sentinel-app: Write, no Admin, no lock headers)
        └─ 3. Request lock ──> Isolated Retention Service (sentinel-retention)
                                 └─> SeaweedFS S3 (PutObjectRetention / PutObjectLegalHold)
```

---

## 2. Threat Model

| Threat | Mitigation |
|---|---|
| Compromised web API / `sentinel-app` attempts to shorten retention or clear legal hold | `sentinel-app` lacks `PutObjectRetention`, `PutObjectLegalHold`, `BypassGovernanceRetention`, and `Admin`. |
| Compromised retention service attempts to upload/overwrite or delete evidence | `sentinel-retention` lacks `Write`, `Delete`, `Read`, `BypassGovernanceRetention`, and `Admin`. |
| Forensic worker modifies original evidence or lock state | `sentinel-forensics-ro` has read-only access to `sentinel-evidence-vault` (`Read`, `List`, `GetObjectRetention`, `GetObjectLegalHold`, `GetBucketObjectLockConfiguration`). |
| Accidental release of a Legal Hold (`PutObjectLegalHold` allows both `ON` and `OFF`) | Restrict `sentinel-retention` behind strict internal authorization, dual-control approval policy for `OFF`, and mandatory append-only audit logging. |
| Retention service outage leaves newly uploaded object unlocked | **Mitigated (Milestone 0.7.2):** `sentinel-evidence-vault` now enforces bucket-level default retention (`COMPLIANCE`, `365 days`) automatically on write. Evidence still must not transition to `TRUSTED` until lock state is verified. |
| Direct bypass via internal filer (`8888`) or Docker volumes | Internal network segmentation, loopback-only S3 exposure locally, TLS/mTLS (`security.toml`) and strict host access controls in production. |

---

## 3. Identity Separation & Authorization Boundaries

| Identity | Allowed Actions (on `sentinel-evidence-vault`) | Explicitly Excluded |
|---|---|---|
| `sentinel-app` | `Read`, `Write`, `List`, `Tagging` | `Admin`, `PutObjectRetention`, `PutObjectLegalHold`, `BypassGovernanceRetention` |
| `sentinel-forensics-ro` | `Read`, `List`, `GetObjectRetention`, `GetObjectLegalHold`, `GetBucketObjectLockConfiguration` | `Write`, `Delete`, `PutObjectRetention`, `PutObjectLegalHold`, `BypassGovernanceRetention`, `Admin` |
| `sentinel-retention` | `List`, `GetObjectRetention`, `PutObjectRetention`, `GetObjectLegalHold`, `PutObjectLegalHold`, `GetBucketObjectLockConfiguration` | `Admin`, `Read`, `Write`, `Delete`, `BypassGovernanceRetention`, `PutObjectLockConfiguration` |
| `sentinel-admin` | Full administration (break-glass / infrastructure only) | Never mounted or configured in normal runtime services |

---

## 4. Credential Isolation

- `sentinel-retention` credentials reside solely in the ignored secret store (`infra/seaweedfs/secrets/s3.json`, mode `0600`) and, when implemented, only inside the isolated retention service's secret injection context.
- The main API backend (`sentinel-app`), frontend/BFF, and forensic workers **never** receive `sentinel-retention` or `sentinel-admin` credentials.
- No credentials are logged, echoed, hardcoded, or committed to Git.

---

## 5. Operations & Workflows

### 5.1 Retention Placement
1. Caller submits `{evidence_id, bucket, key, version_id, retention_mode, retain_until_utc}`.
2. Service validates caller identity, bucket allowlist (`sentinel-evidence-vault` only), policy-compliant mode (`COMPLIANCE` or approved `GOVERNANCE`), and minimum future UTC timestamp.
3. Service checks current retention (`GetObjectRetention`) to prevent unintended downgrades.
4. Service applies retention (`PutObjectRetention`) for the exact `version_id`.
5. Service verifies resulting state (`GetObjectRetention`) and returns verified metadata to caller.
6. Emit append-only audit event (`RETENTION_APPLIED` or `RETENTION_FAILED`).

### 5.2 Legal-Hold Workflow
- **Place (`ON`):** Authorized investigator/case workflow requests hold with documented `reason` and `case_id` / `evidence_id`. Service calls `PutObjectLegalHold(Status="ON")` on the exact `version_id`, verifies via `GetObjectLegalHold`, and logs `LEGAL_HOLD_ENABLED`.
- **Release (`OFF`):** Higher-privilege workflow requiring explicit authorization, documented justification (and dual-control approval in production), before calling `PutObjectLegalHold(Status="OFF")` and logging `LEGAL_HOLD_RELEASED`.

### 5.3 Governance Bypass Restriction
- `sentinel-retention` **never** holds `BypassGovernanceRetention`.
- Governance bypass is reserved exclusively for audited break-glass administration via `sentinel-admin` (and cannot override `COMPLIANCE` retention or active `LEGAL HOLD`).

---

## 6. Failure Handling

- Any error, timeout, or verification mismatch leaves evidence in **`QUARANTINED / PROTECTION_FAILED`**.
- The ingestion workflow must **never** record an object as `ACTIVE / TRUSTED` without verified retention/hold confirmation.
- Partial failures trigger idempotent retry or operator alert; `COMPLIANCE`-locked orphan objects are reconciled into PostgreSQL manifests, never deleted.

---

## 7. Future PostgreSQL Audit Table Requirements

When backend migrations introduce `audit` schema tables:
- Owned by `sentinel_x_migrator` (never accessible at runtime).
- `sentinel_x_app` retains `SELECT, INSERT` **only** (no `UPDATE`, `DELETE`, `TRUNCATE`).
- Default `PUBLIC` `EXECUTE` on functions created by `sentinel_x_migrator` is revoked (implemented in Milestone 0.7.1).
- Append-only enforcement triggers (`BEFORE UPDATE OR DELETE OR TRUNCATE` raising an exception) must be attached as defense-in-depth.
- Every retention/legal-hold mutation logs `evidence_id`, `version_id`, `actor_id`, `actor_role`, UTC timestamp, action, previous state, new state, reason, and verification outcome.
