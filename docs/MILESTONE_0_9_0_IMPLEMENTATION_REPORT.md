# Milestone 0.9.0 — Case Management & Forensic Intelligence Foundation Report

> **Milestone:** 0.9.0 — Case Management & Forensic Intelligence Foundation  
> **Date:** 2027-01-01  
> **Active Workspace:** `/home/rithishwaran/Projects/Sentinal-X` (WSL2 Ubuntu `26.04.1 LTS`, native ext4)  
> **PostgreSQL Backup (pre-migration):** `/home/rithishwaran/.local/state/sentinel-x-backups/0.9.0-20270101T115628Z/sentinel_x_pre_090.dump` (`0600`, `18K`)  
> **Initial HEAD:** `801fbaad01f59ad831abd7fa937b55d8da9f47ec` (`main` -> `origin/main`)  
> **Official Remote:** `https://github.com/Rithishwaran1816/SENTINAL-X.git`

---

## 1. Objective & Scope

Implement a real, database-backed **Case Management & Forensic Intelligence Foundation** enabling authorised investigators to organise independent evidence into cases while preserving evidence immutability, Object Lock protections, and append-only chain of custody.

---

## 2. Database Schema & Alembic Migration (`0002_case_management`)

Applied cleanly via `MIGRATION_DATABASE_URL` (`sentinel_x_migrator`) on top of `0001_initial_foundation`.

| Table | Schema | Owner | Purpose & Key Constraints |
|---|---|---|---|
| `cases` | `public` | `sentinel_x_migrator` | Unique `case_reference`, `title`, `description`, `category` check constraint, `status` check constraint (`OPEN`, `IN_PROGRESS`, `UNDER_REVIEW`, `CLOSED`), `created_by_user_id` FK (`RESTRICT`), UTC timestamps, `closed_at` |
| `case_investigators` | `public` | `sentinel_x_migrator` | Assigned investigator ACL per case; unique `(case_id, user_id)`, FK to `users` (`RESTRICT`) and `cases` (`CASCADE`) |
| `case_evidence` | `public` | `sentinel_x_migrator` | Many-to-many link preserving **independent evidence**; FK to `evidence_items` (`RESTRICT`), partial unique index `uq_case_evidence_active_pair` on `(case_id, evidence_id) WHERE status = 'ACTIVE'`, `status` in `('ACTIVE', 'DETACHED')`, reason + detach metadata |
| `custody_events` | `audit` | `sentinel_x_migrator` | Append-only chain-of-custody log (`sentinel_x_app` has `SELECT, INSERT` only); `trg_custody_events_prevent_update_delete` & `trg_custody_events_prevent_truncate` invoke `audit.prevent_audit_mutation()` |

**Evidence Independence Guarantee:** Associating evidence with one or more cases creates reference rows in `public.case_evidence` only—**zero** SeaweedFS duplication, **zero** retention modification. Detaching marks the link `DETACHED` with timestamp, actor, and reason while preserving the original evidence item, S3 object, and audit/custody history.

---

## 3. Case Lifecycle & RBAC

**Validated Lifecycle Transitions (`ALLOWED_CASE_TRANSITIONS`):**
- `OPEN` → `IN_PROGRESS`, `CLOSED`
- `IN_PROGRESS` → `UNDER_REVIEW`, `OPEN`, `CLOSED`
- `UNDER_REVIEW` → `IN_PROGRESS`, `CLOSED`
- `CLOSED` → *(terminal in 0.9.0; rejects updates and evidence associations with `409 Conflict`)*

**Explicit Permissions Added (`backend/app/core/security.py`):**
- `analyst`: `case:read` (assigned cases only)
- `investigator`: `case:create`, `case:read`, `case:update`, `case:assign`, `case:associate_evidence`, `custody:read`
- `forensics_engineer`: `case:read`, `case:associate_evidence`, `custody:read`
- `auditor`: `case:read`, `custody:read` (read-only oversight)
- `admin`: full case permissions

**Non-Disclosure IDOR Control:** Unassigned users querying a case ID receive **`404 Not Found`** (never `403` revealing case existence).

---

## 4. API Endpoints (`/api/v1/cases`)

| Method & Path | Permission | Purpose |
|---|---|---|
| `POST /api/v1/cases` | `case:create` | Create case + auto-assign creator + audit & custody event |
| `GET /api/v1/cases` | `case:read` | List only authorised cases (paginated, optional `status` filter) |
| `GET /api/v1/cases/{case_id}` | `case:read` | Retrieve case details (non-disclosure `404`) |
| `PATCH /api/v1/cases/{case_id}` | `case:update` | Update `title`/`description`/`category` (blocked if `CLOSED`) |
| `POST /api/v1/cases/{case_id}/status` | `case:update` | Validated lifecycle transition + audit & custody event |
| `GET /api/v1/cases/{case_id}/activity` | `case:read` | Case-scoped append-only `audit.audit_events` |
| `POST /api/v1/cases/{case_id}/investigators` | `case:assign` | Assign active investigator (`409` duplicate) |
| `DELETE /api/v1/cases/{case_id}/investigators/{user_id}` | `case:assign` | Remove investigator assignment + audit & custody event |
| `GET /api/v1/cases/{case_id}/investigators` | `case:read` | List assigned investigators |
| `POST /api/v1/cases/{case_id}/evidence` | `case:associate_evidence` | Associate existing evidence (`409` duplicate active) |
| `GET /api/v1/cases/{case_id}/evidence` | `case:read` | List associated evidence (optional `include_detached`) |
| `POST /api/v1/cases/{case_id}/evidence/{evidence_id}/detach` | `case:associate_evidence` | Detach link without deleting evidence |
| `GET /api/v1/cases/{case_id}/evidence/{evidence_id}/integrity` | `integrity:read` | Live `HeadObject` metadata check in case context + custody event |
| `GET /api/v1/cases/{case_id}/custody` | `custody:read` | Append-only `audit.custody_events` scoped to case |

---

## 5. Verification Results

| Check | Result | Status |
|---|---|---|
| `ruff check backend` | `All checks passed!` (`0` errors) | **`PASS`** |
| `ruff format --check backend tests` | `51 files already formatted` | **`PASS`** |
| `mypy --explicit-package-bases backend/app backend/workers` | `Success: no issues found in 43 source files` | **`PASS`** |
| `pytest -v tests/unit tests/integration` | **`35 passed in 6.64s`** (incl. 5 new case unit tests, live `audit.custody_events` append-only RBAC + trigger test, live end-to-end case lifecycle / multi-case link / detach / IDOR / investigator revoke / custody test, and all 28 Milestone 0.8.1 regression tests) | **`PASS`** |
| Docker health | All 6 containers `healthy`; all 5 named volumes intact | **`PASS`** |
| Protected PoC objects | `poc/comp-test.txt` (`COMPLIANCE`), `poc/hold-test.txt` (`Hold=ON`), `poc/m072-default-compliance-365d-verify.txt` (`COMPLIANCE`, `2028-01-01`) — intact | **`PASS`** |

---

## 6. Files Created & Modified in Milestone 0.9.0

- **Created:**
  - `backend/migrations/versions/0002_case_management.py`
  - `backend/app/modules/cases/{__init__,models,schemas,service,router}.py`
  - `tests/unit/test_cases.py`
  - `tests/integration/test_cases_live.py`
  - `docs/MILESTONE_0_9_0_IMPLEMENTATION_REPORT.md`
- **Modified:**
  - `backend/app/core/errors.py` (added `ConflictError` / HTTP `409`)
  - `backend/app/core/security.py` (added explicit case & custody RBAC permissions)
  - `backend/app/api/v1/router.py` (mounted `/cases` router)
  - `backend/migrations/env.py` (registered case models in Alembic metadata)
  - `docs/DEVELOPMENT_ROADMAP.md`

---

## 7. Known Limitations & GitHub Delivery Status

- **Legal/Regulatory Disclaimer:** Having append-only custody events does not by itself constitute legal or regulatory compliance.
- **Deferred Work:** Frontend Next.js UI for case management, dual-control legal-hold release API, full streaming re-hash worker, and internal SeaweedFS TLS/mTLS.
- **GitHub Delivery Status:**
  - `gh` CLI is **not installed** in this WSL environment, so automated PR creation cannot be executed here.
  - Because prior Milestones **0.4–0.8.1** remain **uncommitted** in the local working tree—and the Milestone 0.9.0 instructions explicitly forbid silently committing previous milestones as part of Milestone 0.9.0—committing/pushing only `0.9.0` onto `feature/milestone-0.9.0-case-management` without its parent files (`backend/app/core/security.py`, `backend/migrations/env.py`, `backend/app/api/v1/router.py`) would leave the branch non-runnable on GitHub.
  - Therefore, **no commit or push was executed**; all files remain cleanly preserved on `main` for review and explicit commit sequencing (commit 0.4–0.8.1 foundation first, then branch `feature/milestone-0.9.0-case-management` and push).

---

## 8. Recommended Next Milestone — 1.0.0 (or 0.9.1 Git Baseline + 1.0.0 Frontend BFF)

1. **0.9.1 (Recommended Housekeeping):** Explicitly review & commit the Milestone 0.4–0.8.1 foundation and Milestone 0.9.0 case management as clean, separate commits/PRs on GitHub.
2. **1.0.0 (Frontend BFF & Forensic Operations UI):** Connect Next.js BFF to FastAPI `/api/v1` with secure HttpOnly sessions, implement case list/detail/evidence association/custody timeline views, streaming re-hash worker (`verify_integrity`), and dual-control legal-hold approval workflow.
