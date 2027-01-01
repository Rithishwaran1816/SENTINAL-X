# Infrastructure Setup & Operations Guide — Sentinel X

> **Milestone:** 0.6 — Infrastructure Foundation  
> **Compose File:** [infra/docker-compose.yml](file:///home/rithishwaran/Projects/Sentinal-X/infra/docker-compose.yml)

---

## 1. Local Configuration Files

| File | Tracked in Git | Purpose |
|---|---|---|
| `.env` (and `infra/.env` symlink) | **No** (`.gitignore`) | Local development credentials & connection strings |
| `infra/redis/secrets/redis.conf` | **No** (`.gitignore`, mode `0640`) | Redis `requirepass`, AOF/RDB persistence, disabled dangerous commands (`0640` allows container `redis` UID `999` / GID `1000` read access) |
| `infra/seaweedfs/secrets/s3.json` | **No** (`.gitignore`, mode `0600`) | SeaweedFS S3 static identities (`sentinel-admin`, `sentinel-app`, `sentinel-forensics-ro`, `sentinel-retention`) |
| `infra/postgres/init/01-roles.sh` | **Yes** | Idempotent bootstrap creating `sentinel_x_migrator` and `sentinel_x_app` roles & schema permissions |
| `infra/redis/redis.example.conf` | **Yes** | Sanitized Redis configuration template |
| `infra/seaweedfs/s3.example.json` | **Yes** | Sanitized SeaweedFS S3 identity template |

---

## 2. Operational Commands

Run all commands from the repository root (`/home/rithishwaran/Projects/Sentinal-X`):

- **Start stack (detached):**
  ```bash
  docker compose --env-file .env -f infra/docker-compose.yml up -d
  ```
- **Check service status & health:**
  ```bash
  docker compose --env-file .env -f infra/docker-compose.yml ps
  ```
- **Follow logs:**
  ```bash
  docker compose --env-file .env -f infra/docker-compose.yml logs -f
  ```
- **Stop services (preserves all data & volumes):**
  ```bash
  docker compose --env-file .env -f infra/docker-compose.yml stop
  ```
- **Restart services:**
  ```bash
  docker compose --env-file .env -f infra/docker-compose.yml restart
  ```

> **WARNING:** Never run `docker compose down -v` or `docker volume prune` against active development or evidence volumes.
> **NOTE:** `sentinel-evidence-vault` enforces bucket-level default retention (**`COMPLIANCE`, `365 Days`**) on all newly uploaded objects. New objects cannot be deleted for 365 days even by `sentinel-admin`.

---

## 3. Health Checks

| Service | Health Check Command | Interval / Retries |
|---|---|---|
| `postgres` | `pg_isready -U ${POSTGRES_USER} -d ${POSTGRES_DB}` | `10s` / `5` |
| `redis` | `redis-cli -a "$REDIS_PASSWORD" --no-auth-warning ping \| grep -q PONG` | `10s` / `5` |
| `seaweedfs-master` | `wget -q -O /dev/null http://127.0.0.1:9333/cluster/status` | `10s` / `5` |
| `seaweedfs-volume` | `wget -q -O /dev/null http://127.0.0.1:8080/status` | `10s` / `5` |
| `seaweedfs-filer` | `wget -q -O /dev/null http://127.0.0.1:8888/` | `10s` / `5` |
| `seaweedfs-s3` | `nc -z 127.0.0.1 8333` | `10s` / `5` |

---

## 4. Backup & Recovery Strategy

### 4.1 PostgreSQL 18 Backup & Restore
- **Logical Backup (recommended for schema + data portability):**
  ```bash
  docker exec sentinel-x-postgres pg_dump -U sentinel_x_admin -Fc sentinel_x > sentinel_x_$(date +%F).dump
  ```
- **Restore & Verify:**
  ```bash
  cat sentinel_x_YYYY-MM-DD.dump | docker exec -i sentinel-x-postgres pg_restore -U sentinel_x_admin -d sentinel_x --clean --if-exists
  docker exec sentinel-x-postgres psql -U sentinel_x_app -d sentinel_x -c "\dt public.*; \dt audit.*"
  ```

### 4.2 Redis Backup & Restore
- **Snapshot Trigger + Volume Backup:**
  ```bash
  docker exec sentinel-x-redis sh -c 'redis-cli -a "$REDIS_PASSWORD" --no-auth-warning BGSAVE'
  docker run --rm -v sentinel-x-redis-data:/data -v "$PWD":/backup alpine:3.21 tar czf /backup/redis_$(date +%F).tar.gz -C /data .
  ```
- **Restore & Verify:** Stop `redis`, extract archive into `sentinel-x-redis-data`, start `redis`, and verify `PING` and `DBSIZE`.

### 4.3 SeaweedFS Metadata & Object Data Backup & Restore
- **Consistent Volume Snapshot:** Stop `seaweedfs-s3`, `seaweedfs-filer`, `seaweedfs-volume`, `seaweedfs-master` cleanly (`docker compose -f infra/docker-compose.yml stop seaweedfs-s3 seaweedfs-filer seaweedfs-volume seaweedfs-master`), then archive all three volumes (`sentinel-x-seaweedfs-master`, `sentinel-x-seaweedfs-volume`, `sentinel-x-seaweedfs-filer`) together so filer metadata and volume blocks stay synchronized:
  ```bash
  for vol in sentinel-x-seaweedfs-master sentinel-x-seaweedfs-volume sentinel-x-seaweedfs-filer; do
    docker run --rm -v "${vol}:/data:ro" -v "$PWD":/backup alpine:3.21 tar czf "/backup/${vol}_$(date +%F).tar.gz" -C /data .
  done
  ```
- **Restore & Verify:** Extract each archive back into its corresponding volume while SeaweedFS services are stopped, start the stack, and verify object versions, retention metadata, legal-hold state, and SHA-256 digests on `sentinel-evidence-vault`.

---

## 5. Backend Startup & Testing (WSL Ubuntu)

Run from `/home/rithishwaran/Projects/Sentinal-X`:

- **Apply migrations (uses `MIGRATION_DATABASE_URL` / `sentinel_x_migrator`):**
  ```bash
  .venv/bin/alembic -c backend/alembic.ini upgrade head
  ```
- **Run API locally (uses `DATABASE_URL` / `sentinel_x_app`):**
  ```bash
  .venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
  ```
- **Run unit & live integration tests:**
  ```bash
  .venv/bin/pytest -v tests/unit tests/integration
  ```
