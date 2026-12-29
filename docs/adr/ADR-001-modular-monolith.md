# ADR-001: Modular Monolith

- **Status:** Approved (Milestone 0.2)
- **Date:** Milestone 0.2 Baseline

## Context

Sentinel X spans eleven distinct security, forensics, intelligence, and governance domains (`audit`, `iam`, `event_ingestion`, `threat_intel`, `evidence`, `cases`, `detection`, `forensics`, `correlation`, `cybersecurity_intelligence`, `reporting`). Early-stage distributed microservices would introduce network serialization overhead, distributed transaction complexity around chain-of-custody, and operational fragility without delivering immediate scaling benefits.

## Decision

Adopt a **Modular Monolith** backend under `backend/app/modules/` containing the eleven canonical domain modules:
- Every module owns its internal database models, schemas, and private helpers.
- Cross-module imports of internal models or private functions are strictly prohibited.
- Inter-module communication occurs exclusively through explicit public service interfaces using typed DTOs or domain events.

## Consequences

- **Positive:** Strong transactional consistency for evidence ingestion, custody, and audit logging; simpler local development, testing, and deployment; clear domain boundaries that remain extractable if future scaling requires it.
- **Negative / Trade-offs:** Requires disciplined code review and import-boundary enforcement so modules do not leak internal models across boundaries.
