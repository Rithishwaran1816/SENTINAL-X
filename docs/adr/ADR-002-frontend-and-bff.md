# ADR-002: Frontend and BFF

- **Status:** Approved (Milestone 0.2)
- **Date:** Milestone 0.2 Baseline

## Context

Sentinel X handles sensitive forensic metadata, session credentials, and internal service endpoints that must never be exposed directly to browser clients. The UI also requires an interactive, type-safe web application for investigators, forensic analysts, and auditors.

## Decision

Use **Next.js, React, and TypeScript** as both the web UI and a dedicated **Backend-for-Frontend (BFF)**:
- Browsers communicate exclusively with the Next.js BFF over HTTPS/TLS.
- The BFF terminates client sessions, validates requests, and proxies authenticated calls to the internal FastAPI backend.
- Direct browser access to FastAPI, PostgreSQL, Redis, or object storage is prohibited.

## Consequences

- **Positive:** Enforces a clean security perimeter, hides internal service topology and tokens from client-side JavaScript, and enables end-to-end TypeScript type safety at the UI/BFF boundary.
- **Negative / Trade-offs:** Introduces an additional server hop between browser and FastAPI, requiring explicit BFF timeout and error-forwarding handling.
