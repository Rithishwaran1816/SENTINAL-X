# Product Requirements Document (PRD) — Sentinel X

> **Status:** Approved Baseline (Milestone 0.2 Reconciled in Milestone 0.3)

## 1. Product Overview

Sentinel X is a digital forensics, evidence integrity, and cybersecurity intelligence platform enabling investigators and analysts to ingest, verify, store, correlate, analyze, and report on digital evidence and security events without compromising original artifacts or chain-of-custody records.

## 2. User Roles

- **Administrator**: Manages IAM policies, system configuration, and security governance.
- **Case Lead / Investigator**: Creates and manages investigative cases, links independent evidence items by reference, and reviews intelligence findings.
- **Forensic Analyst**: Registers/ingests evidence, triggers read-only forensic processing jobs, and executes dual-hash integrity verification.
- **Auditor / Reviewer**: Inspects tamper-evident audit logs, chain-of-custody records, and integrity verification history.

## 3. Core Workflows

1. **Evidence Ingestion & Dual-Hash Registration (`evidence`)**: Register digital evidence independently of any case; the backend computes SHA-256 and BLAKE3 digests, stores the raw payload in object storage, and records initial custody and audit entries.
2. **Case Association (`cases` ↔ `evidence`)**: Associate registered evidence items with one or more cases by `evidence_id` reference without duplicating or mutating underlying evidence objects.
3. **Event Ingestion, Detection & Correlation (`event_ingestion`, `detection`, `correlation`, `threat_intel`)**: Ingest and normalize security events, enrich with threat intelligence, and correlate related activity.
4. **Read-Only Forensic Processing (`forensics`, `backend/workers/`)**: Dispatch asynchronous background jobs via Redis to analyze evidence copies/streams while keeping original evidence strictly read-only.
5. **Integrity Verification (`evidence`, `audit`)**: Recompute and compare SHA-256 and BLAKE3 digests on demand or at lifecycle transitions; flag mismatches immediately and log tamper-evident audit events.
6. **Intelligence & Reporting (`cybersecurity_intelligence`, `reporting`)**: Synthesize intelligence assessments and generate structured investigative and compliance reports.

## 4. Functional Requirements

- **FR-1 Independent Evidence Identity**: Evidence entities must exist and maintain custody independently of cases.
- **FR-2 Server-Side Dual Hashing**: The backend must independently compute and verify both SHA-256 and BLAKE3 digests on ingestion and verification.
- **FR-3 Immutable Original Evidence**: Forensic processing must be strictly read-only on original evidence objects.
- **FR-4 Chain of Custody & Auditability**: Every access, transfer, case association, and verification event must be recorded in custody and tamper-evident audit logs.
- **FR-5 Asynchronous Job Coordination**: Long-running forensic, correlation, and reporting jobs must execute in background workers coordinated via Redis.
- **FR-6 Fail-Closed Authentication (`iam`)**: Unauthenticated or misconfigured production requests must fail closed and be denied.

## 5. Non-Functional Requirements

- **NFR-1 Modular-Monolith Isolation**: The 11 canonical domain modules must communicate strictly via typed DTOs and public service interfaces without cross-module internal imports.
- **NFR-2 Tiered Network Isolation**: Browser clients interact only with the Next.js BFF; FastAPI, PostgreSQL, Redis, and object storage remain on isolated internal tiers.
- **NFR-3 Tamper-Evident Auditability**: Audit logs use cryptographic chaining/HMAC for tamper detection; storage-level immutability depends on verified WORM/Object Lock controls.
- **NFR-4 Storage PoC Gate**: SeaweedFS remains a candidate object storage backend until its Object Lock PoC passes.
