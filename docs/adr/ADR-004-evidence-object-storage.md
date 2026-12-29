# ADR-004: Evidence Object Storage

- **Status:** Approved (Milestone 0.2 — Candidate Pending PoC)
- **Date:** Milestone 0.2 Baseline

## Context

Digital forensic artifacts can be large binary payloads unsuitable for relational database BLOB storage. At the same time, legal and forensic defensibility requires that stored evidence objects remain protected against accidental or unauthorized modification.

## Decision

Adopt an object storage abstraction for raw evidence payloads with **SeaweedFS** selected as the **candidate** storage system, subject to the following binding conditions:
- SeaweedFS **must pass an Object Lock (WORM) Proof of Concept (PoC)** before being finalized for production evidence storage.
- Original evidence objects must **never** be modified by forensic processing; workers operate strictly in read-only mode on original artifacts and write derived outputs separately.

## Consequences

- **Positive:** Keeps PostgreSQL lean for transactional metadata while isolating binary evidence behind a clean storage interface that can be swapped if SeaweedFS fails the Object Lock PoC.
- **Negative / Trade-offs:** Production storage commitment is gated on completing the Object Lock PoC in Milestone 0.4+; until verified, storage-level immutability cannot be claimed.
