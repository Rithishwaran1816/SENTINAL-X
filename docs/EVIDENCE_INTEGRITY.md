# Evidence Integrity & Chain of Custody — Sentinel X

> **Status:** Foundational Documentation (Milestone 0.3)

## 1. Independent Evidence Identity

- Evidence exists **independently of cases**.
- Each ingested evidence artifact receives a unique, persistent server-generated identifier and lifecycle record before or regardless of association with any investigative case.
- Case associations link to evidence by reference; closing or modifying a case must not destroy or alter underlying evidence identity.

## 2. Evidence Lifecycle

1. **Ingestion**: Evidence stream/payload is received by the server.
2. **Server-Side Hashing**: The server independently computes **SHA-256** and **BLAKE3** digests.
3. **Storage & Lock**: Payload is written to object storage; metadata and dual hashes are persisted in PostgreSQL.
4. **Custody Recording**: Initial custody entry is recorded in custody and tamper-evident audit logs.
5. **Read-Only Forensic Processing**: Workers read evidence without modifying the original object; derived artifacts are stored separately.
6. **Periodic / On-Demand Verification**: Digests are recomputed and compared against stored baseline hashes.
7. **Archival / Disposition**: Governed by retention and legal-hold policies.

## 3. Custody Records

Every custody-relevant action (ingestion, read access for analysis, export, case link/unlink, verification) must record:
- Evidence ID
- Actor identity and role
- Timestamp (UTC)
- Action type and context/reason
- Verification outcome (when applicable)

## 4. Dual-Hash Verification (SHA-256 & BLAKE3)

- **Server-Side Computation**: Client-supplied hashes may be recorded as metadata for comparison, but **SHA-256 and BLAKE3 are always independently computed and verified by the server**.
- **Both Must Match**: An evidence item passes integrity verification only if both SHA-256 and BLAKE3 match the baseline digests recorded at ingestion.

## 5. Integrity Failures

If a verification check detects a mismatch in either SHA-256 or BLAKE3 (or missing object):
- Mark the evidence integrity status as **FAILED / COMPROMISED** immediately.
- Emit a high-priority, tamper-evident audit log event.
- Block downstream forensic trust/reporting on the affected artifact until investigated.

## 6. Storage Protection

- Original evidence must **never** be modified by forensic processing.
- **SeaweedFS** is the candidate object storage system, **subject to passing an Object Lock (WORM) Proof of Concept (PoC)** before production commitment.
