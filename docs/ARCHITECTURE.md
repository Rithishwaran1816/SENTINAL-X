# System Architecture — Sentinel X

> **Status:** Approved Milestone 0.2 Architecture (Reconciled in Milestone 0.3)

## 1. Architectural Style

Sentinel X uses a **Modular Monolith** backend (`FastAPI`, Python) paired with a **Next.js Backend-for-Frontend (BFF)** (`React`, `TypeScript`), **PostgreSQL** for transactional relational persistence, **Redis** for asynchronous job coordination, and an object storage layer (**SeaweedFS** candidate pending Object Lock PoC validation).

## 2. High-Level Component Topology

- **Frontend / BFF (`frontend/`)**: Next.js (React, TypeScript) serving the operator UI and acting as the exclusive Backend-for-Frontend (BFF) communicating with the FastAPI backend.
- **Backend Modular Monolith (`backend/app/`)**: FastAPI application exposing REST/BFF APIs (`backend/app/api/`), shared core primitives and storage/auth abstractions (`backend/app/core/`), and eleven isolated domain modules (`backend/app/modules/`).
- **Background Workers (`backend/workers/`)**: Asynchronous worker processes coordinated via Redis for heavy ingestion, detection, correlation, and read-only forensic processing tasks.
- **Relational Database (`PostgreSQL`, `backend/migrations/`)**: Primary transactional store with Alembic-managed schema migrations.
- **Evidence Object Storage (`SeaweedFS` candidate)**: Stores raw immutable evidence payloads; subject to passing an Object Lock (WORM) PoC before production commitment.

## 3. Canonical Domain Modules (11 Modules)

The backend modular monolith is organized into **eleven canonical domain modules** under `backend/app/modules/`:

| # | Domain Module | Package Name | Primary Responsibility |
|---|---|---|---|
| 1 | Audit & Monitoring | `audit` | Tamper-evident security/custody audit logging and system health/monitoring telemetry. |
| 2 | IAM | `iam` | Identity, fail-closed authentication, role-based access control, and session enforcement. |
| 3 | Event Ingestion | `event_ingestion` | Normalized ingestion and validation of incoming security/telemetry events. |
| 4 | Threat Intelligence | `threat_intel` | External/authorized threat feeds, IOC enrichment, and advisory context. |
| 5 | Evidence Management | `evidence` | Independent evidence identity, lifecycle, custody records, and server-side dual-hash (SHA-256 + BLAKE3) verification. |
| 6 | Case Management | `cases` | Investigative case lifecycle, investigator assignments, and reference-based evidence linking. |
| 7 | Detection Engine | `detection` | Rule-based and analytical threat/anomaly detection across ingested events. |
| 8 | Digital Forensics | `forensics` | Strictly read-only forensic analysis workflows over evidence copies/streams. |
| 9 | Correlation Engine | `correlation` | Cross-event and cross-entity temporal/contextual correlation. |
| 10 | Cybersecurity Intelligence | `cybersecurity_intelligence` | Synthesized cyber posture, risk context, and intelligence assessments. |
| 11 | Reporting | `reporting` | Structured investigative, compliance, and chain-of-custody report generation. |

*(Supporting capabilities—such as object storage adapters and Redis job-queue abstractions—reside in shared infrastructure under `backend/app/core/` and `backend/workers/`, while custody and dual-hash integrity verification live within the `evidence` domain boundary.)*

## 4. Modular-Monolith Boundaries & Approved Dependencies

1. **No Cross-Module Internal Imports**: A domain module must **never** import another module's internal ORM models, database tables, or private helpers.
2. **Typed DTOs & Public Interfaces**: All cross-module calls must pass through explicit public service interfaces using typed Pydantic DTOs or domain events. The dependency matrix below authorizes **only** public-interface/DTO consumption—never direct internal imports.
3. **Approved Module Dependency Matrix (Acyclic DAG)**:

| Module | Dependencies |
|---|---|
| Audit & Monitoring | Core |
| IAM | Core, Audit |
| Event Ingestion | Core, Audit |
| Threat Intelligence | Core, Audit |
| Evidence Management | Core, Audit |
| Case Management | Core, IAM, Evidence Management, Audit |
| Detection Engine | Core, Event Ingestion, Threat Intelligence, Audit |
| Digital Forensics | Core, Evidence Management (read-only), Audit |
| Correlation Engine | Core, Detection, Threat Intelligence, Forensics, Case Management, Audit |
| Cybersecurity Intelligence | Core, Detection, Threat Intelligence, Case Management, Correlation, Audit |
| Reporting | Core, Case Management, Evidence Management, Forensics, Correlation, Audit |

## 5. Background Job Boundaries

- `backend/workers/` executes long-running tasks (forensic analysis, bulk correlation, scheduled threat-intel sync, report rendering) dispatched via Redis.
- Workers invoke domain module public interfaces and never bypass `evidence` read-only guarantees or `audit` logging.

## 6. Evidence & Case Lifecycle Independence

- `evidence` owns artifact identity, custody chain, and SHA-256 + BLAKE3 digests **independently of `cases`**.
- `cases` links to evidence by reference (`evidence_id`). Closing, archiving, or deleting a case must never alter or destroy underlying evidence records or custody history.

## 7. Frontend / BFF / Backend & Storage Boundaries

- **Browser ↔ Next.js BFF**: HTTPS/TLS; browsers never communicate directly with FastAPI, PostgreSQL, Redis, or SeaweedFS.
- **Next.js BFF ↔ FastAPI Backend**: Authenticated internal API boundary; `iam` fails closed if auth configuration is missing or invalid.
- **Storage & Integrity**: Original evidence in object storage is strictly read-only for forensic workers; PostgreSQL stores transactional metadata, custody logs, and dual hashes.
