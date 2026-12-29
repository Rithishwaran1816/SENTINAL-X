# Security Architecture — Sentinel X

> **Status:** Foundational Documentation (Milestone 0.3)

## 1. Authentication Boundaries

- **Fail-Closed Principle**: Production authentication must **fail closed**. If identity providers, signing keys, or session validation mechanisms are misconfigured, expired, or unreachable, access must be denied by default.
- **BFF Boundary**: The Next.js BFF handles client-facing session termination and forwards authenticated context to the FastAPI backend.
- **No Hardcoded Secrets**: All secrets, signing keys, and credentials must be supplied via environment configuration (`.env`, never committed to Git).

## 2. Authorization Principles

- Enforce role-based and case/evidence-scoped authorization checks on the server (FastAPI backend), never relying solely on frontend UI hiding.
- Principle of least privilege for service accounts, database roles, and worker processes.

## 3. Network Isolation

- **Public/Edge Tier**: Only the Next.js frontend/BFF is exposed to user traffic.
- **Application Tier**: FastAPI backend and background workers reside on an isolated internal network.
- **Data & Storage Tier**: PostgreSQL, Redis, and object storage (SeaweedFS candidate) must not be publicly exposed.

## 4. Tamper-Evident Audit Logging

- Security-relevant events (authentication attempts, authorization denials, evidence ingestion, custody transfers, integrity checks, and case modifications) must be recorded in the audit log.
- Audit logging is **tamper-evident** (e.g., cryptographic chaining or HMAC verification), **not automatically immutable**. True immutability depends on external WORM/Object Lock controls that must be independently verified.

## 5. Secure Configuration & Threat Considerations

- `.env` and key material are excluded via `.gitignore`.
- `.env.example` documents required variables using non-secret placeholders only.
- Original evidence is never mutated by forensic workers, mitigating accidental or malicious evidence tampering during analysis.
- Server-side dual hashing (SHA-256 + BLAKE3) protects against single-algorithm collision/manipulation assumptions and client-reported hash spoofing.
