# ADR-006: Authentication and Audit Logging

- **Status:** Approved (Milestone 0.2)
- **Date:** Milestone 0.2 Baseline

## Context

A forensic and intelligence platform must prevent unauthorized access when identity configuration is degraded or missing, and must maintain a verifiable record of all security-relevant and custody-relevant actions capable of detecting post-hoc tampering.

## Decision

Enforce **fail-closed production authentication** (`iam`) and **tamper-evident audit logging with independent audit checkpoints** (`audit`):
- Production authentication must **fail closed** (`AUTH_FAIL_CLOSED=true`): if signing keys, identity providers, or session state are missing, expired, or invalid, access is denied by default.
- Security and custody events are recorded in a **hash-chained / HMAC-verified** audit log (`audit`) so that any **deleted, reordered, or modified** audit entries are detectable via hash-chain verification.
- **Periodic verification** validates the audit hash chain on schedule and on demand.
- **Independently preserved checkpoints or exports** are generated and stored separately from the primary operational database so historical chain roots cannot be silently rewritten.
- Documentation and architecture explicitly preserve the distinction between **tamper-evident logging** (detecting tampering) and **guaranteed immutable storage** (which requires verified external WORM/Object Lock controls).

## Consequences

- **Positive:** Prevents silent security bypasses during misconfiguration and enables independent detection of deleted, reordered, or modified audit log entries via hash-chain verification and external checkpoints.
- **Negative / Trade-offs:** Misconfigured production auth blocks all access until resolved, and key/checkpoint management for audit HMAC keys and exported checkpoints must be operated securely outside version control.
