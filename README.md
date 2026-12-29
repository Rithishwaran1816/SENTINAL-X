# Sentinel X

## Project Introduction

**Sentinel X** is a digital forensics, evidence integrity, and investigation platform designed around strict chain-of-custody guarantees, modular domain boundaries, and verifiable server-side cryptographic integrity.

## Objectives

- Preserve digital evidence independently of investigative cases so evidence lifecycle and custody remain intact across case boundaries.
- Enforce server-side dual-hash verification (SHA-256 and BLAKE3) on ingestion and verification workflows, ensuring original evidence is never modified by forensic processing.
- Maintain a clean modular-monolith backend with strict module boundaries, backed by a Next.js Backend-for-Frontend (BFF) and PostgreSQL/Redis infrastructure.
- Provide tamper-evident audit logging and fail-closed production authentication.

## Scope

The platform encompasses:
- **Frontend & BFF**: Next.js, React, and TypeScript application acting as the Backend-for-Frontend.
- **Backend Modular Monolith**: FastAPI application organized into eleven domain modules with isolated data models and internal helpers.
- **Asynchronous Processing**: Background workers coordinated via Redis for forensic and verification tasks.
- **Evidence Storage**: Object storage layer (with SeaweedFS as the candidate system pending Object Lock PoC validation).
- **Governance & Integrity**: Chain-of-custody tracking, dual-hash verification, and tamper-evident audit trails.

## Development Status

- **Milestone 0.1**: Completed.
- **Milestone 0.2 (System Architecture)**: Completed and approved.
- **Milestone 0.3 (Repository Foundation and Documentation)**: **In Progress / Current Milestone** — Establishing repository structure, configuration templates, foundational documentation, and ADR templates.

> **Note:** No application source code, runtime dependencies, or infrastructure services are installed or operational at this stage.
