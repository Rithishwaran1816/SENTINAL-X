# ADR-005: Dual Hash Integrity

- **Status:** Approved (Milestone 0.2)
- **Date:** Milestone 0.2 Baseline

## Context

Relying on client-supplied hashes or a single cryptographic hash algorithm introduces risks of client spoofing, ingestion tampering, or single-algorithm weakness over long evidence retention periods. Additionally, tying evidence lifecycle to investigative cases risks orphaned or invalidated custody records when cases close.

## Decision

Enforce **independent evidence identity** and **server-side dual-hash verification** using **SHA-256 and BLAKE3**:
- Evidence entities exist independently of cases; cases reference evidence by `evidence_id`.
- On ingestion and on every integrity verification check, the backend server independently computes both **SHA-256** and **BLAKE3** digests.
- Both digests must match the baseline digests for verification to pass; any mismatch immediately marks the artifact as `FAILED / COMPROMISED` and emits a high-priority audit event.

## Consequences

- **Positive:** Eliminates trust in client-reported digests, provides defense-in-depth across two distinct cryptographic hash families, and preserves evidence chain-of-custody across case boundaries.
- **Negative / Trade-offs:** Slightly higher CPU cost on ingestion and verification due to computing two digests per payload.
