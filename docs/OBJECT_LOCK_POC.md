# SeaweedFS Object Lock Proof of Concept — Sentinel X

> **Milestone:** 0.6.6 — Object Lock Proof of Concept  
> **Candidate System:** `chrislusf/seaweedfs:4.59` (S3 Gateway on `127.0.0.1:8333`)  
> **Client:** `boto3 1.45.10` (`s3v4`, path addressing)  
> **Buckets Tested:** `sentinel-evidence-vault` (Object Lock enabled), `sentinel-forensic-scratch` (standard, no Object Lock)  
> **Recorded Date:** 2026-12-30

---

## 1. Executive Verdict

**Conditioned Pass for Local Development; Production Gate Requires IAM Refinement.**

SeaweedFS `4.59` successfully enforced Object Lock bucket creation, versioning, `GOVERNANCE` retention, `COMPLIANCE` retention (blocking even `sentinel-admin` with `BypassGovernanceRetention=True` and blocking retention shortening), `LEGAL HOLD`, versioned delete markers, least-privilege read-only forensic separation, and full restart persistence across all four SeaweedFS containers.

**Milestone 0.7.0 / 0.7.1 Update (Resolved):** The initial Milestone 0.6.6 limitation finding has been **superseded**. Source-code inspection of SeaweedFS `4.59` (commit `60e76eee9`) and isolated live PoC testing confirmed that SeaweedFS `4.59` **does** support dedicated, granular Object Lock actions in static `s3.json` (`GetObjectRetention`, `PutObjectRetention`, `GetObjectLegalHold`, `PutObjectLegalHold`, `GetBucketObjectLockConfiguration`, `PutBucketObjectLockConfiguration`, `BypassGovernanceRetention`) **without granting `Admin`**. See [ADVANCED_IAM_OBJECT_LOCK_REVIEW.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/ADVANCED_IAM_OBJECT_LOCK_REVIEW.md) and [MILESTONE_0_7_1_IMPLEMENTATION_REPORT.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/MILESTONE_0_7_1_IMPLEMENTATION_REPORT.md).

**Milestone 0.7.2 Update (Default Retention Active):** `sentinel-evidence-vault` is now configured with bucket-level default retention: **`COMPLIANCE`, `365 Days`**. Ordinary uploads by `sentinel-app` without Object Lock headers automatically inherit `COMPLIANCE` retention for 365 days (verified on `poc/m072-default-compliance-365d-verify.txt`). See [MILESTONE_0_7_2_RETENTION_POLICY_REPORT.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/MILESTONE_0_7_2_RETENTION_POLICY_REPORT.md).

**Remaining Production Gates:** Internal SeaweedFS TLS/mTLS, host/volume isolation, and application-layer dual-control for `PutObjectLegalHold(OFF)` remain production requirements.

---

## 2. Detailed Test Results (All 7 Required Tests)

### TEST 1 — Object Lock and Versioning
- **Objective:** Verify `sentinel-evidence-vault` supports Object Lock enablement and object versioning.
- **Exact Operation:**
  - `s3_admin.create_bucket(Bucket="sentinel-evidence-vault", ObjectLockEnabledForBucket=True)`
  - `s3_admin.get_object_lock_configuration(Bucket="sentinel-evidence-vault")`
  - `s3_admin.get_bucket_versioning(Bucket="sentinel-evidence-vault")`
  - `s3_app.put_object(Bucket="sentinel-evidence-vault", Key="poc/test1.txt", Body=b"v1-data")` and `b"v2-data"`
- **Expected Result:** Bucket created with `ObjectLockEnabled: Enabled`, versioning `Status: Enabled`, and two distinct `VersionId`s returned.
- **Actual Result:**
  - `get_object_lock_configuration`: `{'ObjectLockEnabled': 'Enabled'}`
  - `get_bucket_versioning`: `Status: 'Enabled'`
  - `v1 VersionId`: `6709efcae4fb423088baa9d45db78e77`; `v2 VersionId`: `6709efcae3f5c238c1be05ec5ff4417e` (`list_object_versions` returned 2 versions).
- **Result:** **PASS**
- **Known Limitations:** None observed for bucket-level enablement and versioning.

### TEST 2 — Governance Retention
- **Objective:** Verify `GOVERNANCE` retention resists deletion by ordinary application credentials and without bypass.
- **Exact Operation:**
  - Attempt `s3_app.put_object(..., Key="poc/gov-test.txt", ObjectLockMode="GOVERNANCE", ObjectLockRetainUntilDate=now+1d)`
  - Place object via `s3_admin.put_object(...)` (`VersionId: 6709efc5aff9ddf648f97185cc27822c`)
  - Attempt `delete_object(..., VersionId=gov_ver)` as `sentinel-app` (without and with `BypassGovernanceRetention=True`) and `sentinel-admin` (without and with `BypassGovernanceRetention=True`).
- **Expected Result:** Deletion without bypass denied; non-admin bypass denied; admin bypass allowed.
- **Actual Result:**
  - `gov_put_by_app`: `DENIED (AccessDenied)`
  - `gov_put_by_admin`: `ALLOWED` (`RetainUntilDate: 2026-12-31 15:02:23`)
  - `gov_delete_app_no_bypass`: `DENIED (AccessDenied)`
  - `gov_delete_app_with_bypass`: `DENIED (AccessDenied)`
  - `gov_delete_admin_no_bypass`: `DENIED (AccessDenied)`
  - `gov_delete_admin_with_bypass`: `ALLOWED`
- **Result:** **PASS (with IAM placement caveat)**
- **Known Limitations:** Non-admin `sentinel-app` (`Write`) cannot attach `ObjectLockMode="GOVERNANCE"` during `PutObject` under static `s3.json`.

### TEST 3 — Compliance Retention
- **Objective:** Verify `COMPLIANCE` retention resists deletion and retention shortening even by privileged admin credentials.
- **Exact Operation:**
  - Place `poc/comp-test.txt` (`COMPLIANCE`, `now + 1d`, `VersionId: 6709efc5abea5440bb8e805b21f67cfe`, SHA-256 `17c33f088cc6a336967279f31a1d8d1403c41c61c9a12e69ee8d4f68a12630ee`)
  - Attempt `delete_object` as `sentinel-app`, `sentinel-admin` (no bypass), and `sentinel-admin` (`BypassGovernanceRetention=True`).
  - Attempt `s3_admin.put_object_retention` with shorter `RetainUntilDate = now + 1h`.
- **Expected Result:** All deletions and retention-shortening attempts denied.
- **Actual Result:**
  - `comp_put_by_app`: `DENIED (AccessDenied)`; `comp_put_by_admin`: `ALLOWED`
  - `comp_delete_app_no_bypass`: `DENIED (AccessDenied)`
  - `comp_delete_admin_no_bypass`: `DENIED (AccessDenied)`
  - `comp_delete_admin_with_bypass`: `DENIED (AccessDenied)`
  - `comp_shorten_retention_admin`: `DENIED (AccessDenied)`
- **Result:** **PASS (with IAM placement caveat)**
- **Known Limitations:** Same `PutObject` `AccessDenied` for non-admin `sentinel-app` when specifying `ObjectLockMode="COMPLIANCE"`.

### TEST 4 — Legal Hold
- **Objective:** Verify Legal Hold (`ON`) can be applied and blocks deletion by both application and admin identities.
- **Exact Operation:**
  - Place `poc/hold-test.txt` (`ObjectLockLegalHoldStatus="ON"`, `VersionId: 6709efc5a84ce325622cec4a8c6847c8`, SHA-256 `30a4f4129c9cc16abb5d784bcf722715674e8493f95fa6300229222ae4bf408c`)
  - Query `get_object_legal_hold`
  - Attempt `delete_object` as `sentinel-app` and `sentinel-admin`.
- **Expected Result:** Legal Hold reports `ON` and both delete attempts are denied.
- **Actual Result:**
  - `hold_put_by_app`: `DENIED (AccessDenied)`; `hold_put_by_admin`: `ALLOWED`
  - `get_object_legal_hold`: `{'Status': 'ON'}`
  - `hold_delete_app`: `DENIED (AccessDenied)`
  - `hold_delete_admin`: `DENIED (AccessDenied)`
- **Result:** **PASS (with IAM placement caveat)**
- **Known Limitations:** Non-admin `sentinel-app` cannot set `ObjectLockLegalHoldStatus="ON"` under static `s3.json`.

### TEST 5 — Least-Privilege IAM
- **Objective:** Verify `sentinel-app` cannot alter bucket/lock configuration and `sentinel-forensics-ro` is strictly read-only on `sentinel-evidence-vault` while able to write derived outputs to `sentinel-forensic-scratch`.
- **Exact Operation:**
  - `sentinel-app`: `delete_bucket`, `put_object_lock_configuration`, `put_object_retention` on `sentinel-evidence-vault`
  - `sentinel-forensics-ro`: `get_object` on `sentinel-evidence-vault`, `put_object` on `sentinel-evidence-vault`, `delete_object` on `sentinel-evidence-vault`, `put_object` on `sentinel-forensic-scratch`
- **Expected Result:** Admin/lock mutations by `sentinel-app` denied; `sentinel-forensics-ro` allowed to read vault and write scratch, denied writing/deleting vault.
- **Actual Result:**
  - `app_delete_vault_bucket`: `DENIED (AccessDenied)`
  - `app_put_lock_config`: `DENIED (AccessDenied)`
  - `app_put_retention`: `DENIED (AccessDenied)`
  - `ro_get_vault_object`: `ALLOWED (bytes)`
  - `ro_put_vault_object`: `DENIED (AccessDenied)`
  - `ro_delete_vault_object`: `DENIED (AccessDenied)`
  - `ro_put_scratch_object`: `ALLOWED (dict)`
- **Result:** **PASS**
- **Known Limitations:** Static `s3.json` uses coarse action verbs (`Admin`, `Read`, `Write`, `List`, `Tagging`), which is why `sentinel-app` lacked granular `PutObjectRetention`/`PutObjectLegalHold` without `Admin`.

### TEST 6 — Versioned Delete Behaviour
- **Objective:** Verify unversioned `delete_object` creates a delete marker while preserving prior versions.
- **Exact Operation:**
  - Upload `poc/ver-del.txt` twice (`vd1`, `vd2`)
  - Call `s3_app.delete_object(Bucket="sentinel-evidence-vault", Key="poc/ver-del.txt")` without `VersionId`
  - Inspect `list_object_versions` and read `vd1` by `VersionId`.
- **Expected Result:** Delete marker created; both versions remain intact and readable by `VersionId`.
- **Actual Result:**
  - `DeleteMarker: True`, `VersionId: 6709efc5931919a75e08f00e2395a2f8`
  - `list_object_versions`: `Versions: 2`, `DeleteMarkers: 1`
  - `get_object(..., VersionId=vd1)` returned `b'vd-v1'`
- **Result:** **PASS**
- **Known Limitations:** None observed.

### TEST 7 — Restart Persistence
- **Objective:** Verify object payloads, SHA-256 integrity, versions, `COMPLIANCE` retention, and `LEGAL HOLD` enforcement survive full SeaweedFS restart.
- **Exact Operation:**
  - Restart `seaweedfs-master`, `seaweedfs-volume`, `seaweedfs-filer`, and `seaweedfs-s3` and wait for all 4 health checks.
  - Re-read `poc/comp-test.txt` and `poc/hold-test.txt`, verify SHA-256, query `get_object_retention` and `get_object_legal_hold`, and re-attempt `delete_object` as `sentinel-admin`.
- **Expected Result:** Payloads, hashes, retention, legal hold, and delete denials all persist.
- **Actual Result:**
  - `post_restart_comp_sha256_match`: `True`
  - `post_restart_hold_sha256_match`: `True`
  - `post_restart_comp_retention`: `{'Mode': 'COMPLIANCE', 'RetainUntilDate': 2026-12-31 15:02:23}`
  - `post_restart_hold_status`: `{'Status': 'ON'}`
  - `post_restart_comp_delete` (`sentinel-admin`): `DENIED (AccessDenied)`
  - `post_restart_hold_delete` (`sentinel-admin`): `DENIED (AccessDenied)`
- **Result:** **PASS**
- **Known Limitations:** In-container restarts preserve Docker named volumes; host-level disk/filesystem immutability still depends on host/volume security.

---

## 3. Milestone 0.6.9 Follow-Up: Static IAM & Object Lock Metadata Verification

> **Recorded Date:** 2027-01-01  
> **Scope:** Read-only and non-mutating IAM verification against `chrislusf/seaweedfs:4.59` (`sentinel-evidence-vault`, `sentinel-forensic-scratch`).

### 3.1 Additional Verified API Behavior

Using the existing `sentinel-app` (`Read, Write, List, Tagging`) and `sentinel-forensics-ro` (`Read, List`) credentials against live `sentinel-x-seaweedfs-s3`:

| S3 API Operation | `sentinel-app` | `sentinel-forensics-ro` | Notes |
|---|---|---|---|
| `get_object_lock_configuration` | `DENIED (AccessDenied)` | `DENIED (AccessDenied)` | Requires `Admin` under static `s3.json` |
| `get_object_retention` | `DENIED (AccessDenied)` | `DENIED (AccessDenied)` | Requires `Admin` under static `s3.json` |
| `get_object_legal_hold` | `DENIED (AccessDenied)` | `DENIED (AccessDenied)` | Requires `Admin` under static `s3.json` |
| `put_object_retention` (nonexistent key) | `DENIED (AccessDenied)` | `DENIED (AccessDenied)` | Requires `Admin` under static `s3.json` |
| `put_object_legal_hold` (nonexistent key) | `DENIED (AccessDenied)` | `DENIED (AccessDenied)` | Requires `Admin` under static `s3.json` |
| `get_bucket_versioning` | `ALLOWED` (`Enabled`) | `ALLOWED` (`Enabled`) | Readable with `List`/`Read` |
| `list_object_versions` | `ALLOWED` | `ALLOWED` | Readable with `List` |
| `head_object` (on `poc/comp-test.txt` & `poc/hold-test.txt`) | `ALLOWED` | `ALLOWED` | **Returns `ObjectLockMode`, `ObjectLockRetainUntilDate`, and `ObjectLockLegalHoldStatus`** |

**Key Practical Finding:** Although `GetObjectRetention` and `GetObjectLegalHold` return `AccessDenied` for non-admin identities, `HeadObject` succeeds for both `sentinel-app` and `sentinel-forensics-ro` and exposes the object's retention mode, retention expiry, and legal hold status headers. Non-admin verification jobs can therefore verify lock state via `HeadObject` without requiring `Admin` credentials.

### 3.2 Corrected Static `s3.json` Capabilities (Superseded Milestone 0.6.9 Assumption)

> [!IMPORTANT]
> An earlier Milestone 0.6.9 draft stated that SeaweedFS `4.59` static `s3.json` supported only five coarse verbs (`Admin`, `Read`, `Write`, `List`, `Tagging`) based on outdated `weed s3 -h` help text. **Milestone 0.7.0 disproved that assumption.**

Direct inspection of SeaweedFS `4.59` commit `60e76eee9` (`weed/s3api/s3_constants/s3_actions.go`, `s3api_server.go`, `s3api_object_retention.go`, `s3api_object_handlers_put.go`) and isolated live testing proved that static `s3.json` enforces dedicated, bucket-scoped Object Lock actions without `Admin`:

- `GetObjectRetention` / `PutObjectRetention`
- `GetObjectLegalHold` / `PutObjectLegalHold`
- `GetBucketObjectLockConfiguration` / `PutBucketObjectLockConfiguration`
- `BypassGovernanceRetention`

### 3.3 Current Least-Privilege Identity Responsibilities (Milestone 0.7.1)

| Identity | Responsibility | Key Exclusions |
|---|---|---|
| `sentinel-app` | Ordinary `Read`, `Write`, `List`, `Tagging` on vault & scratch | No `Admin`, no `PutObjectRetention`, no `PutObjectLegalHold`, no `BypassGovernanceRetention` |
| `sentinel-forensics-ro` | Read-only vault inspection including `GetObjectRetention`, `GetObjectLegalHold`, `GetBucketObjectLockConfiguration`; scratch read/write | No vault `Write`/`Delete`, no lock mutations, no `BypassGovernanceRetention`, no `Admin` |
| `sentinel-retention` | Dedicated retention & legal-hold management on `sentinel-evidence-vault` (`List`, `Get/PutObjectRetention`, `Get/PutObjectLegalHold`, `GetBucketObjectLockConfiguration`) | No `Admin`, no general `Write`, no `Delete`, no `BypassGovernanceRetention`, no `PutObjectLockConfiguration` |
| `sentinel-admin` | Infrastructure administration only (never exposed to runtime app) | Not used for normal application traffic |

See [ADVANCED_IAM_OBJECT_LOCK_REVIEW.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/ADVANCED_IAM_OBJECT_LOCK_REVIEW.md) and [RETENTION_SERVICE_SECURITY_DESIGN.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/RETENTION_SERVICE_SECURITY_DESIGN.md) for full details.
