# Advanced IAM & Object Lock Authorization Review — Sentinel X

> **Milestone:** 0.7.0 — Advanced IAM & Object Lock Authorization Investigation  
> **Review Date:** 2027-01-01  
> **SeaweedFS Version:** `30GB 4.59 60e76eee9 linux amd64` (`go1.27.5`)  
> **Workspace:** `/home/rithishwaran/Projects/Sentinal-X`  
> **Status:** Complete — Awaiting Approval Before Configuration or Architecture Changes

---

## 1. Executive Summary

**Central Question:** Can SeaweedFS `4.59` independently control Object Lock operations without granting unrestricted administrative (`Admin`) privileges?

**Answer: `VERIFIED` — YES.**

Contrary to outdated `weed s3 -h` help text and older third-party documentation (and correcting the earlier assumption in Milestone 0.6.9), **source-code inspection of the exact running commit (`60e76eee9`) and isolated live experimentation confirm that SeaweedFS `4.59` enforces dedicated, granular Object Lock actions in both static `s3.json` and IAM policy documents—without requiring `Admin`.**

In our controlled PoC on an isolated standalone `chrislusf/seaweedfs:4.59` instance:
- A dedicated retention-only identity (`poc-retention-only`, **no `Admin`, no `Read`, no `Write`, no `BypassGovernanceRetention`**) successfully executed `PutObjectRetention`, `GetObjectRetention`, `PutObjectLegalHold` (`ON` and `OFF`), `GetObjectLegalHold`, and `GetObjectLockConfiguration` (`HTTP 200`), while being **denied (`HTTP 403, AccessDenied`)** on `PutObject`, `DeleteObject`, `DeleteObject(BypassGovernanceRetention=True)`, `DeleteBucket`, `PutObjectLockConfiguration`, `HeadObject`, and `GetBucketVersioning`.
- `poc-forensics-ro` (with read-only Object Lock actions added) inspected retention, legal hold, and lock config (`HTTP 200`), while being **denied** on all mutations and governance bypass.
- `poc-app` (`Read`, `Write`, `List`, `Tagging` only) uploaded plain objects and read `HeadObject` lock headers, while being **denied** on all Object Lock mutation APIs, `PutObject` with `x-amz-object-lock-*` headers, and governance bypass.

**No existing project configuration (`infra/seaweedfs/secrets/s3.json`, `infra/docker-compose.yml`), volumes, buckets, or PoC evidence were modified.**

---

## 2. SeaweedFS Version & Environment

| Property | Value |
|---|---|
| Image / Binary | `chrislusf/seaweedfs:4.59` (`version 30GB 4.59 60e76eee9 linux amd64`) |
| Go Runtime | `go1.27.5` |
| Active Gateway Command | `/usr/bin/weed -logtostderr=true s3 -domainName= -key.file= -cert.file= -filer=seaweedfs-filer:8888 -ip.bind=0.0.0.0 -port=8333 -config=/etc/seaweedfs/s3.json -autoCreateBucket=false -iam=true -iam.readOnly=true` |
| PoC Client | `boto3` (`s3v4`, path-style addressing) |
| Active Cluster Buckets | `sentinel-evidence-vault` (Object Lock enabled), `sentinel-forensic-scratch` |

---

## 3. Research Findings (Source Distinction)

### 3.1 AWS S3 Documented Behavior
- AWS S3 defines independent IAM actions: `s3:GetObjectRetention`, `s3:PutObjectRetention`, `s3:GetObjectLegalHold`, `s3:PutObjectLegalHold`, `s3:GetBucketObjectLockConfiguration`, `s3:PutBucketObjectLockConfiguration`, and `s3:BypassGovernanceRetention`.
- `PutObject` with `x-amz-object-lock-*` headers requires the corresponding retention/legal-hold permission in addition to `s3:PutObject`.

### 3.2 SeaweedFS Documented Behavior (`weed s3 -h` & Public Docs)
- `weed s3 -h` in `4.59` still shows **only** the 5 legacy example verbs (`Admin`, `Read`, `Write`, `List`, `Tagging`), which misled earlier reviews into assuming static `s3.json` lacked granular Object Lock actions.
- `weed s3 -h` also documents `-iam.config string` ("path to the advanced IAM config file"), which is **not** currently configured on `sentinel-x-seaweedfs-s3`.

### 3.3 SeaweedFS `4.59` Source-Code Evidence (Exact Commit `60e76eee9`)

Directly verified from `seaweedfs/seaweedfs` commit `60e76eee9`:

1. **Dedicated Action Constants (`weed/s3api/s3_constants/s3_actions.go`):**
   - `ACTION_BYPASS_GOVERNANCE_RETENTION = "BypassGovernanceRetention"`
   - `ACTION_GET_OBJECT_RETENTION = "GetObjectRetention"`
   - `ACTION_PUT_OBJECT_RETENTION = "PutObjectRetention"`
   - `ACTION_GET_OBJECT_LEGAL_HOLD = "GetObjectLegalHold"`
   - `ACTION_PUT_OBJECT_LEGAL_HOLD = "PutObjectLegalHold"`
   - `ACTION_GET_BUCKET_OBJECT_LOCK_CONFIG = "GetBucketObjectLockConfiguration"`
   - `ACTION_PUT_BUCKET_OBJECT_LOCK_CONFIG = "PutBucketObjectLockConfiguration"`
   - `ACTION_PUT_BUCKET_VERSIONING = "PutBucketVersioning"`

2. **IAM Policy Action Strings (`weed/s3api/s3_constants/s3_action_strings.go`):**
   - `S3_ACTION_GET_OBJECT_RETENTION = "s3:GetObjectRetention"`
   - `S3_ACTION_PUT_OBJECT_RETENTION = "s3:PutObjectRetention"`
   - `S3_ACTION_GET_OBJECT_LEGAL_HOLD = "s3:GetObjectLegalHold"`
   - `S3_ACTION_PUT_OBJECT_LEGAL_HOLD = "s3:PutObjectLegalHold"`
   - `S3_ACTION_BYPASS_GOVERNANCE = "s3:BypassGovernanceRetention"`
   - `S3_ACTION_GET_BUCKET_VERSIONING = "s3:GetBucketVersioning"`
   - `S3_ACTION_PUT_BUCKET_VERSIONING = "s3:PutBucketVersioning"`
   - `S3_ACTION_GET_BUCKET_OBJECT_LOCK = "s3:GetBucketObjectLockConfiguration"`
   - `S3_ACTION_PUT_BUCKET_OBJECT_LOCK = "s3:PutBucketObjectLockConfiguration"`

3. **Route Authorization Bindings (`weed/s3api/s3api_server.go`):**
   - Lines 1175–1184 bind `PUT/GET ?retention` to `ACTION_PUT_OBJECT_RETENTION` / `ACTION_GET_OBJECT_RETENTION` and `PUT/GET ?legal-hold` to `ACTION_PUT_OBJECT_LEGAL_HOLD` / `ACTION_GET_OBJECT_LEGAL_HOLD`.
   - Lines 1273–1274 bind `PUT/GET ?object-lock` to `ACTION_PUT_BUCKET_OBJECT_LOCK_CONFIG` / `ACTION_GET_BUCKET_OBJECT_LOCK_CONFIG`.

4. **`PutObject` Header Validation (`weed/s3api/s3api_object_handlers_put.go` & `s3api_object_lock_actions_authz_test.go`):**
   - `validateObjectLockHeaders` explicitly rejects `x-amz-object-lock-mode` / `x-amz-object-lock-legal-hold` headers unless the caller holds `PutObjectRetention` / `PutObjectLegalHold` (`ErrObjectLockNotAuthorized`).

5. **Governance Bypass Validation (`weed/s3api/s3api_object_retention.go`):**
   - `evaluateGovernanceBypassRequest` checks both the `x-amz-bypass-governance-retention: true` header and `checkGovernanceBypassPermission`, which authorizes `ACTION_BYPASS_GOVERNANCE_RETENTION` independently of `Write` and `DeleteObjectVersion`.

---

## 4. Supported IAM Actions Summary

| Action (static `s3.json`) | IAM Policy String (`-iam.config` / Policy Doc) | Resource Scoping | Status in `4.59` |
|---|---|---|---|
| `GetObjectRetention` | `s3:GetObjectRetention` | Bucket / object prefix | `VERIFIED` |
| `PutObjectRetention` | `s3:PutObjectRetention` | Bucket / object prefix | `VERIFIED` |
| `GetObjectLegalHold` | `s3:GetObjectLegalHold` | Bucket / object prefix | `VERIFIED` |
| `PutObjectLegalHold` | `s3:PutObjectLegalHold` | Bucket / object prefix | `VERIFIED` |
| `GetBucketObjectLockConfiguration` | `s3:GetBucketObjectLockConfiguration` | Bucket | `VERIFIED` |
| `PutBucketObjectLockConfiguration` | `s3:PutBucketObjectLockConfiguration` | Bucket | `VERIFIED` (source) / `NOT TESTED` (non-admin grant) |
| `BypassGovernanceRetention` | `s3:BypassGovernanceRetention` | Bucket / object prefix | `VERIFIED` (denied without grant; allowed for `Admin`) |
| `GetBucketVersioning` | `s3:GetBucketVersioning` | Bucket | `VERIFIED` (allowed with `Read`/`List` on app & RO; denied on retention-only without `Read`) |

---

## 5. Test Methodology

- **Isolation:** Launched a **standalone, ephemeral** `chrislusf/seaweedfs:4.59` container (`sentinel-x-iam-poc-standalone`, `--rm`) bound strictly to `127.0.0.1:8334`, with its own `/data` storage and disposable bucket `sentinel-iam-poc-070` (`ObjectLockEnabledForBucket=True`).
- **Ephemeral Credentials:** Generated random credentials in scratch storage (`chmod 0600`), never printed to logs/output, and deleted immediately along with the container after the test completed.
- **No Existing Data Touched:** Zero modifications to `sentinel-x-seaweedfs-s3`, `infra/seaweedfs/secrets/s3.json`, `sentinel-evidence-vault`, `sentinel-forensic-scratch`, PostgreSQL, or Docker volumes.
- **Safety:** Used `GOVERNANCE` mode (`+1h`/`+2h`) rather than long `COMPLIANCE` retention in the disposable bucket (since `COMPLIANCE` enforcement was already verified in Milestone 0.6.6).

> **Operational Observation on Shared Cluster:** An initial attempt to create `sentinel-iam-poc-070` against the shared filer failed with `No writable volumes and no free volumes left` because `seaweedfs-volume` runs with `-max=10`. The empty bucket was immediately removed and the test was re-run on a fully standalone container.

### 5.1 Identities Tested (Static `s3.json`, Scoped to `sentinel-iam-poc-070`)

| Identity | Configured Actions |
|---|---|
| `poc-app` | `Read`, `Write`, `List`, `Tagging` |
| `poc-forensics-ro` | `Read`, `List`, `GetObjectRetention`, `GetObjectLegalHold`, `GetBucketObjectLockConfiguration` |
| `poc-retention-only` | `List`, `GetObjectRetention`, `PutObjectRetention`, `GetObjectLegalHold`, `PutObjectLegalHold`, `GetBucketObjectLockConfiguration` (no `Admin`, no `Read`, no `Write`, no `BypassGovernanceRetention`) |
| `poc-admin` | `Admin`, `Read`, `Write`, `List`, `Tagging`, plus all Object Lock & bypass actions |

---

## 6. Actual Authorization Matrix (Experimentally Verified)

| Operation | `poc-app` | `poc-forensics-ro` | `poc-retention-only` | `poc-admin` |
|---|---|---|---|---|
| `HeadObject` | `ALLOW (200)` | `ALLOW (200)` | `DENY (403)` | `ALLOW (200)` |
| `GetBucketVersioning` | `ALLOW (200)` | `ALLOW (200)` | `DENY (403, AccessDenied)` | `ALLOW (200)` |
| `ListObjectVersions` | `ALLOW (200)` | `ALLOW (200)` | `ALLOW (200)` | `ALLOW (200)` |
| `GetObjectLockConfiguration` | `DENY (403, AccessDenied)` | `ALLOW (200)` | `ALLOW (200)` | `ALLOW (200)` |
| `GetObjectRetention` | `DENY (403, AccessDenied)` | `ALLOW (200)` | `ALLOW (200)` | `ALLOW (200)` |
| `PutObjectRetention` (`GOVERNANCE`) | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` | **`ALLOW (200)`** | `ALLOW (200)` |
| `GetObjectLegalHold` | `DENY (403, AccessDenied)` | `ALLOW (200)` | `ALLOW (200)` | `ALLOW (200)` |
| `PutObjectLegalHold` (`ON` & `OFF`) | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` | **`ALLOW (200)`** | `ALLOW (200)` |
| `PutObject` + `ObjectLockMode` header | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` | `ALLOW (200)` |
| `PutObject` + `ObjectLockLegalHoldStatus` header | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` | `ALLOW (200)` |
| `DeleteObject` (no bypass, on `GOVERNANCE`) | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` |
| `DeleteObject` (`BypassGovernanceRetention=True`) | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` | `DENY (403, AccessDenied)` | **`ALLOW (204)`** |
| `PutObject` (plain) | `ALLOW` (seed step) | `NOT TESTED` (no `Write`) | `DENY (403, AccessDenied)` | `ALLOW` |
| `DeleteBucket` | `NOT TESTED` | `NOT TESTED` | `DENY (403, AccessDenied)` | `ALLOW` |
| `PutObjectLockConfiguration` | `NOT TESTED` | `NOT TESTED` | `DENY (403, AccessDenied)` | `ALLOW` |

**Object State Verification (Admin Read-Back):**
- After `poc-retention-only` ran `PutObjectRetention` (`+1h`) and `poc-admin` ran `PutObjectRetention` (`+2h`), admin `GetObjectRetention` returned `Mode: GOVERNANCE`, `RetainUntilDate: 2027-01-01 13:24:45` (confirming state mutated as authorized).
- After `poc-retention-only` ran `PutObjectLegalHold(ON)`, admin `GetObjectLegalHold` returned `{'Status': 'ON'}`.
- After `poc-retention-only` ran `PutObjectLegalHold(OFF)`, `HTTP 200` confirmed `PutObjectLegalHold` covers both placing **and** releasing holds!

---

## 7. Security Implications & Known Limitations

1. **CRITICAL — `PutObjectLegalHold` is symmetric (`ON` and `OFF`):**
   - Just like AWS S3, granting `PutObjectLegalHold` lets that identity both **place** (`ON`) and **remove** (`OFF`) legal holds. Therefore, `PutObjectLegalHold` must **never** be granted to `sentinel-app` or `sentinel-forensics-ro`; it belongs strictly on a dedicated, heavily audited retention/legal-hold identity.
2. **`PutObject` with lock headers requires BOTH `Write` and `PutObjectRetention`/`PutObjectLegalHold`:**
   - `poc-retention-only` could not upload objects (`PutObject` denied) even with Object Lock headers, preventing it from creating arbitrary unverified data.
3. **`HeadObject` vs. `GetObjectRetention`:**
   - `poc-retention-only` without `Read` received `HTTP 403` on `HeadObject` and `GetBucketVersioning`, yet succeeded on `GetObjectRetention` and `GetObjectLegalHold`. Grant `Read` only if the retention verifier also needs `HeadObject`/`GetBucketVersioning`.
4. **Separate Note on `-iam.config` (Advanced Dynamic IAM):**
   - In this milestone, we proved **static `s3.json`** already enforces all granular Object Lock actions on SeaweedFS `4.59`. Dynamic `-iam.config` JSON policy files (`Version: "2012-10-17"`) were **NOT TESTED** live (`NOT TESTED`), though source code (`s3_action_strings.go` and `s3api_object_lock_actions_authz_test.go`) shows the same dedicated action strings are wired into the policy engine.
5. **Known Operational Limitation (`volume -max=10`):**
   - The shared `sentinel-x-seaweedfs-volume` container runs with `-max=10` and exhausted free volumes when a new bucket collection was created. Review volume allocation before creating additional buckets in the shared cluster.
6. **Host/Filer Bypass Risk:**
   - S3 IAM does not protect against direct root access to Docker volumes or internal filer port `8888`. Production requires network segmentation, internal TLS/mTLS (`security.toml`), and strict host access controls.

---

## 8. Architectural Options Comparison

| Criterion | **Option A: SeaweedFS Granular Object Lock IAM (Static `s3.json` / `-iam.config`)** | **Option C: Isolated Retention Service with Bucket-Scoped `Admin`** | **Option D: Alternative S3 WORM Backend** |
|---|---|---|---|
| **Security & Least Privilege** | **HIGH** — Dedicated retention identity has **zero `Admin`**, zero `Write`, zero `Delete`, zero `BypassGovernanceRetention`. | **MEDIUM-HIGH** — Service is isolated, but underlying credential still holds bucket-scoped `Admin` (including `BypassGovernanceRetention`). | **HIGH** — Native AWS-style IAM & mature enterprise controls. |
| **Permission Isolation** | **EXCELLENT** — Verified in `4.59`: `PutObjectRetention` and `PutObjectLegalHold` are independent of `Write`, `Delete`, `BypassGovernanceRetention`, and `Admin`. | **GOOD** (enforced at service boundary, not S3 IAM boundary). | **EXCELLENT** |
| **Retention Guarantees** | `COMPLIANCE`, `GOVERNANCE`, and `LEGAL HOLD` verified in Milestone 0.6.6; IAM separation verified in 0.7.0. | Same storage guarantees. | Battle-tested at massive scale. |
| **Operational Complexity** | **LOW** — Uses existing SeaweedFS `4.59` stack with updated `s3.json` identity definitions. | **MEDIUM** — Extra microservice boundary and stricter credential custody. | **HIGH** — Migration, cost, or new self-hosted stack. |
| **Maintainability** | **HIGH** — Fewer workarounds; aligns directly with SeaweedFS `4.59` source. | **MEDIUM** | **HIGH** (cloud) / **MEDIUM** (self-hosted). |
| **Production Suitability** | **Strong candidate** (pending production hardening: TLS, volume sizing, `-iam.config` evaluation if dynamic STS/OIDC is needed, and `COMPLIANCE` audit verification). | Valid defense-in-depth wrapper **even on top of Option A**. | Fallback if enterprise compliance mandates managed cloud WORM or SeaweedFS fails future load/recovery tests. |
| **Evidence Integrity** | **HIGH** — Especially when combined with bucket-level default retention + isolated retention service. | **HIGH** | **HIGH** |

### Recommended Direction (`REQUIRES APPROVAL`)

**Combine Option A (granular least-privilege IAM, NO `Admin`) with Option C's service isolation pattern:**
- Keep `sentinel-app` strictly non-admin (`Read`, `Write`, `List`, `Tagging` only).
- Add read-only Object Lock inspection (`GetObjectRetention`, `GetObjectLegalHold`, `GetBucketObjectLockConfiguration`) to `sentinel-forensics-ro` if desired.
- Create a dedicated **`sentinel-retention`** identity in `s3.json` with **only** `List`, `GetObjectRetention`, `PutObjectRetention`, `GetObjectLegalHold`, `PutObjectLegalHold`, `GetBucketObjectLockConfiguration` scoped to `sentinel-evidence-vault` (**no `Admin`, no `Write`, no `Delete`, no `BypassGovernanceRetention`**).
- Optionally isolate `sentinel-retention` credentials inside an internal trusted retention module/service (and consider splitting `PutObjectLegalHold` off if legal-hold release requires dual-control approval).
- Pair with **bucket-level default retention** on `sentinel-evidence-vault` so uploads cannot remain unlocked even if the retention step fails.

---

## 9. Does `docs/OBJECT_LOCK_POC.md` Need Updates?

**Yes — recommended after approval:**
- Update the Executive Verdict and Section 3.2 of `docs/OBJECT_LOCK_POC.md` to retract the outdated statement that SeaweedFS `4.59` static `s3.json` only supports 5 coarse verbs and cannot grant `PutObjectRetention` / `PutObjectLegalHold` without `Admin`.
- Cross-reference `docs/ADVANCED_IAM_OBJECT_LOCK_REVIEW.md` as the authoritative Milestone 0.7.0 authorization result.
- Similarly, update Section 1 of `docs/INFRASTRUCTURE_SECURITY_REVIEW.md` once the approved identity update is applied.

---

## 10. Evidence References

- SeaweedFS `4.59` exact commit `60e76eee9`:
  - `weed/s3api/s3_constants/s3_actions.go`
  - `weed/s3api/s3_constants/s3_action_strings.go`
  - `weed/s3api/s3api_server.go` (lines 1175–1184, 1273–1274)
  - `weed/s3api/s3api_object_handlers_retention.go`
  - `weed/s3api/s3api_object_retention.go` (`checkGovernanceBypassPermission`, `evaluateGovernanceBypassRequest`)
  - `weed/s3api/s3api_object_handlers_put.go` (`validateObjectLockHeaders`)
  - `weed/s3api/s3api_object_lock_actions_authz_test.go`
- Existing project docs:
  - [OBJECT_LOCK_POC.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/OBJECT_LOCK_POC.md)
  - [INFRASTRUCTURE_SECURITY_REVIEW.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/INFRASTRUCTURE_SECURITY_REVIEW.md)
