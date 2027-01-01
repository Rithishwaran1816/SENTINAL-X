# Infrastructure Plan — Sentinel X

> **Milestone:** 0.6 — Infrastructure Foundation  
> **Recorded Date:** 2026-12-30  
> **Approved ADRs Referenced:** ADR-001, ADR-002, ADR-003, ADR-004, ADR-005, ADR-006

---

## 1. Architecture Overview

Sentinel X runs its stateful infrastructure as containerized services managed by Docker Compose ([infra/docker-compose.yml](file:///home/rithishwaran/Projects/Sentinal-X/infra/docker-compose.yml)) on an isolated internal Docker bridge network (`sentinel-x-internal`):

- **PostgreSQL 18** (`postgres:18.7-alpine`) — Transactional relational store for cases, evidence metadata, chain-of-custody logs, IAM, and tamper-evident audit records.
- **Redis 8** (`redis:8.12.2-alpine`) — Authenticated, persistence-enabled coordinator for background forensic, correlation, and reporting workers.
- **SeaweedFS 4.59** (`chrislusf/seaweedfs:4.59`) — Candidate S3-compatible object storage tier split into four cooperating services (`seaweedfs-master`, `seaweedfs-volume`, `seaweedfs-filer`, `seaweedfs-s3`), separating immutable original evidence (`sentinel-evidence-vault`) from working copies (`sentinel-forensic-scratch`).

```
Browser  ──(HTTPS)──▶  Next.js BFF  ──(internal)──▶  FastAPI / Workers
                                                          │
                       ┌──────────────────────────────────┼──────────────────────────────────┐
                       ▼                                  ▼                                  ▼
           postgres:5432 (18.7)               redis:6379 (8.12.2)                seaweedfs-s3:8333 (4.59)
         [sentinel_x_migrator /             [requirepass + AOF/RDB]              [sentinel-evidence-vault /
          sentinel_x_app]                                                         sentinel-forensic-scratch]
                                                                                             │
                                                                           seaweedfs-filer:8888 ──▶ volume:8080 / master:9333
```

---

## 2. Container Images & Exact Versions

| Service | Container Name | Image & Pinned Tag | `linux/amd64` Digest |
|---|---|---|---|
| `postgres` | `sentinel-x-postgres` | `postgres:18.7-alpine` | `sha256:e36f9d7e8a6e720033ec2c0e2592d0bcbdd805a9dc76f03345ff107388c4af79` |
| `redis` | `sentinel-x-redis` | `redis:8.12.2-alpine` | `sha256:784c64a831a6005c2f37c2a3442beb9713360aa91f4c8c89e85af2a0e8428c1d` |
| `seaweedfs-master` | `sentinel-x-seaweedfs-master` | `chrislusf/seaweedfs:4.59` | `sha256:0ae9cc12ad39b7e8a6dcbe492051e4087cb260dc42c6dbcf006eca3a81a94c44` |
| `seaweedfs-volume` | `sentinel-x-seaweedfs-volume` | `chrislusf/seaweedfs:4.59` | `sha256:0ae9cc12ad39b7e8a6dcbe492051e4087cb260dc42c6dbcf006eca3a81a94c44` |
| `seaweedfs-filer` | `sentinel-x-seaweedfs-filer` | `chrislusf/seaweedfs:4.59` | `sha256:0ae9cc12ad39b7e8a6dcbe492051e4087cb260dc42c6dbcf006eca3a81a94c44` |
| `seaweedfs-s3` | `sentinel-x-seaweedfs-s3` | `chrislusf/seaweedfs:4.59` | `sha256:0ae9cc12ad39b7e8a6dcbe492051e4087cb260dc42c6dbcf006eca3a81a94c44` |

---

## 3. Network & Port Exposure Design

- **Network:** `sentinel-x-internal` (`driver: bridge`), providing internal Docker DNS (`postgres`, `redis`, `seaweedfs-master`, `seaweedfs-volume`, `seaweedfs-filer`, `seaweedfs-s3`).
- **Host Port Bindings (strictly `127.0.0.1`, never `0.0.0.0`):**
  - `127.0.0.1:5432 -> 5432/tcp` (`postgres`)
  - `127.0.0.1:6379 -> 6379/tcp` (`redis`)
  - `127.0.0.1:8333 -> 8333/tcp` (`seaweedfs-s3`)
- **Unpublished Internal-Only Ports:** `seaweedfs-master` (`9333`, `19333`), `seaweedfs-volume` (`8080`, `18080`), and `seaweedfs-filer` (`8888`, `18888`) are reachable only inside `sentinel-x-internal`.
- **Container Privileges:** All 6 containers run with `Privileged=false` and no host-network mode. SeaweedFS drops root privileges to `seaweed:seaweed` via `/entrypoint.sh`.

---

## 4. Persistent Volumes

| Volume Name | Mounted Container Path | Purpose |
|---|---|---|
| `sentinel-x-postgres-data` | `/var/lib/postgresql` | PostgreSQL 18 cluster data (`PGDATA=/var/lib/postgresql/18/docker`) |
| `sentinel-x-redis-data` | `/data` | Redis AOF (`appendonly.aof`) and RDB (`dump.rdb`) persistence |
| `sentinel-x-seaweedfs-master` | `/data` | SeaweedFS master Raft state & topology metadata |
| `sentinel-x-seaweedfs-volume` | `/data` | SeaweedFS raw volume data blocks |
| `sentinel-x-seaweedfs-filer` | `/data` | SeaweedFS filer metadata store (buckets, versions, lock metadata) |

---

## 5. Security & Credentials Strategy

1. **No Secrets in Git:** High-entropy random credentials live in ignored local files:
   - `.env` (mode `0600`) and symlink `infra/.env -> ../.env`
   - `infra/redis/secrets/redis.conf`
   - `infra/seaweedfs/secrets/s3.json`
   - Sanitized templates are tracked at `.env.example`, `infra/redis/redis.example.conf`, and `infra/seaweedfs/s3.example.json`.
2. **PostgreSQL Role Separation (`infra/postgres/init/01-roles.sh`):**
   - `sentinel_x_admin`: Bootstrap superuser (init/emergency only).
   - `sentinel_x_migrator`: `NOSUPERUSER NOCREATEDB NOCREATEROLE`, owns `public` and `audit` schemas for Alembic migrations.
   - `sentinel_x_app`: `NOSUPERUSER NOCREATEDB NOCREATEROLE`, `USAGE` only on `public` and `audit` (cannot create/drop tables). In `public`, default privileges grant `SELECT, INSERT, UPDATE, DELETE`. In `audit`, default privileges grant **`SELECT, INSERT` only** (no `UPDATE`, `DELETE`, or `TRUNCATE`).
3. **Redis Hardening:** `protected-mode yes`, `requirepass` configured in `redis.conf`, and `FLUSHALL`, `FLUSHDB`, and `DEBUG` disabled via `rename-command`.
4. **SeaweedFS S3 Identity Separation:**
   - `sentinel-admin`: `Admin, Read, Write, List, Tagging` (bucket provisioning & retention administration).
   - `sentinel-app`: Bucket-scoped `Read, Write, List, Tagging` on `sentinel-evidence-vault` and `sentinel-forensic-scratch` (no `Admin`).
   - `sentinel-forensics-ro`: Strictly `Read, List` on `sentinel-evidence-vault`, and `Read, Write, List` on `sentinel-forensic-scratch`.

---

## 6. Production Readiness Gaps

- **TLS / Encryption in Transit:** Local development binds to `127.0.0.1` without TLS; production deployment requires TLS termination / mTLS between BFF, FastAPI, PostgreSQL, Redis, and Object Storage.
- **SeaweedFS IAM Placement Nuance:** In SeaweedFS `4.59` static `s3.json`, setting `ObjectLockMode` / `ObjectLockLegalHoldStatus` on `PutObject` requires `Admin` (or further IAM policy tuning); see [OBJECT_LOCK_POC.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/OBJECT_LOCK_POC.md).
- **Automated Off-Host Backups:** Local backup commands are documented in [INFRASTRUCTURE_SETUP.md](file:///home/rithishwaran/Projects/Sentinal-X/docs/INFRASTRUCTURE_SETUP.md); scheduled encrypted off-host backups are required before production.
