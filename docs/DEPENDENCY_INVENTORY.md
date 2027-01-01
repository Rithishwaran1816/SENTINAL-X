# Dependency Inventory — Sentinel X

> **Milestone:** 0.5.8 — Dependency Preparation  
> **Recorded Date:** 2026-12-30  
> **Environment:** Ubuntu 26.04.1 LTS (WSL2, `x86_64`), Bash, Linux-native workspace (`/home/rithishwaran/Projects/Sentinal-X`)  
> **Status:** Dependencies installed, locked, and smoke-verified. **No application source code, routes, UI pages, database tables, or migrations have been implemented.**

---

## 1. Runtime & Tooling Baseline

| Component | Exact Version | Location / Installation Method | Notes |
| --- | --- | --- | --- |
| Python (project `.venv`) | `3.14.4` | `.venv/bin/python` (pre-existing venv, inode `51834` preserved) | Declared in `.python-version` (`3.14.4`; found empty as a 1-byte newline during inspection and restored to match `.venv` and project spec). |
| `uv` | `0.14.0` (`x86_64-unknown-linux-gnu`) | `/home/rithishwaran/.local/bin/uv` (official Astral user-level installer `https://astral.sh/uv/install.sh`) | Manages `pyproject.toml`, `uv.lock`, and `.venv` syncing. |
| `pip` | `25.1.1` | `.venv/bin/pip` (pre-existing) | Preserved by running `uv sync --inexact`. |
| Node.js | `v26.15.1` | NVM (`/home/rithishwaran/.nvm/versions/node/v26.15.1/bin/node`) | Declared in `.nvmrc` (`26.15.1`). |
| `npm` | `11.21.3` | NVM (`/home/rithishwaran/.nvm/versions/node/v26.15.1/bin/npm`) | Manages `frontend/package.json` and `frontend/package-lock.json`. |
| Docker Engine | `29.10.2` (build `57d3ebd`) | Host/WSL daemon (CLI present) | **Limitation:** Non-interactive shell returned `permission denied` on `unix:///var/run/docker.sock`. Must be resolved before container PoC/service startup. |
| Docker Compose | `v5.8.1` | Docker CLI plugin | Verified via `docker compose version`. No containers started or modified. |

---

## 2. Backend Dependencies (`pyproject.toml` / `uv.lock`)

- **Manifest & Lockfile:** `pyproject.toml` (root), `uv.lock` (root, 326 KB, 70 resolved nodes, 68 installed + pre-existing `pip 25.1.1` = 69 packages in `.venv`).
- **Build Mode:** `[tool.uv] package = false` because no Python application package exists yet.
- **Python Constraint:** `requires-python = ">=3.14"`.
- **Verification:** `uv lock --check` passed; `pip check` reported `No broken requirements found.`; inline import and cryptographic/dialect smoke checks passed.

### 2.1 Direct Production Dependencies

| Package | Exact Installed Version | Purpose | Class | Python 3.14 Compat | Install Method | Security Considerations |
| --- | --- | --- | --- | --- | --- | --- |
| `fastapi` | `0.170.6` | Async REST/BFF API framework & OpenAPI schema generation (ADR-003) | Production | Verified (`>=3.11`) | `uv sync` (`pyproject.toml`) | Uses Pydantic v2 natively (no `pydantic.v1` shim on 3.14). Auth must fail closed in app layer. |
| `uvicorn` (`[standard]`) | `0.58.0` | ASGI server (pulls `uvloop`, `httptools`, `watchfiles`, `websockets`, `pyyaml`, `python-dotenv`) | Production | Verified (`>=3.11`, wheels only) | `uv sync` (`pyproject.toml`) | Bind to internal interface/localhost in dev; disable reload/debug in prod; run behind BFF/reverse proxy. |
| `pydantic` | `2.14.4` | Strict request/response & cross-module DTO validation (ADR-003) | Production | Verified (`>=3.10`) | `uv sync` (`pyproject.toml`) | Legacy `pydantic.v1` is unsupported on Python 3.14 — use v2 APIs exclusively. |
| `pydantic-settings` | `2.16.4` | Typed environment configuration loading | Production | Verified (`>=3.11`) | `uv sync` (`pyproject.toml`) | Never log dumped settings containing secrets; enforce fail-closed validation on startup. |
| `sqlalchemy` (`[asyncio]`) | `2.1.10` | ORM/data-access layer with asyncio support via `greenlet` (ADR-003) | Production | Verified (`>=3.11`) | `uv sync` (`pyproject.toml`) | Parameterized queries only; separate runtime least-privilege DB role from migration role. |
| `psycopg` (`[binary,pool]`) | `3.3.11` | Approved PostgreSQL 18 driver with bundled `libpq` and connection pool (ADR-003) | Production | Verified (`>=3.10`, wheel) | `uv sync` (`pyproject.toml`) | `[binary]` bundles static `libpq`/OpenSSL (no host `gcc`/`libpq-dev` present). Re-evaluate `psycopg[c]` linked to OS-patched `libpq`/OpenSSL for hardened prod containers. |
| `alembic` | `1.20.1` | Schema migrations for `backend/migrations/` (ADR-003) | Production | Verified (`>=3.10`) | `uv sync` (`pyproject.toml`) | Run migrations using a dedicated privileged DB role separate from the app runtime role. |
| `redis` | `8.2.1` | Asynchronous Redis client (`redis.asyncio`) for job coordination (ADR-003) | Production | Verified (`>=3.11`, `py.typed: True`) | `uv sync` (`pyproject.toml`) | Requires TLS/auth on non-local networks; do not serialize untrusted pickles into queues. |
| `pyjwt` (`[crypto]`) | `2.15.1` | JWT signing/verification with symmetric & asymmetric (`cryptography`) algorithms (ADR-006) | Production | Verified (`>=3.9`) | `uv sync` (`pyproject.toml`) | Always enforce explicit `algorithms=[...]`, `iss`, `aud`, and `exp` validation. Chosen over unmaintained `python-jose`. |
| `pwdlib` (`[argon2]`) | `0.4.2` | Password hashing wrapper defaulting to Argon2id via `argon2-cffi` (ADR-006) | Production | Verified (`>=3.11`) | `uv sync` (`pyproject.toml`) | Chosen over legacy `passlib` (FastAPI's current standard). Tune Argon2 memory/time parameters for prod hardware. |
| `cryptography` | `51.0.1` | Low-level cryptographic primitives (AEAD, HMAC, X.509, asymmetric keys) | Production | Verified (wheel, `>=3.9`) | `uv sync` (`pyproject.toml`) | Track security advisories closely; relies on compiled Rust/OpenSSL bindings. |
| `blake3` | `1.0.12` | High-speed server-side BLAKE3 evidence digesting (ADR-005; SHA-256 uses stdlib `hashlib`) | Production | Verified (`>=3.11`, wheel) | `uv sync` (`pyproject.toml`) | Both SHA-256 and BLAKE3 must be computed server-side and both must match on verification. |
| `boto3` | `1.45.10` | S3-compatible object storage client for SeaweedFS candidate (ADR-004) | Production | Verified (`>=3.10`) | `uv sync` (`pyproject.toml`) | Enforce least-privilege IAM creds, TLS in prod, and strict read-only creds for forensic workers. |
| `python-multipart` | `0.0.37` | Multipart streaming upload parsing for FastAPI evidence intake | Production | Verified (`>=3.11`) | `uv sync` (`pyproject.toml`) | Enforce upload size limits, streaming hashing, and temp-file cleanup to avoid DoS. |
| `structlog` | `26.1.0` | Structured JSON logging | Production | Verified (`>=3.10`) | `uv sync` (`pyproject.toml`) | Configure processors to redact credentials, tokens, Authorization headers, and PII. |

### 2.2 Direct Development Dependencies (`[dependency-groups].dev`)

| Package | Exact Installed Version | Purpose | Class | Python 3.14 Compat | Install Method | Security / Maintenance Notes |
| --- | --- | --- | --- | --- | --- | --- |
| `pytest` | `9.2.0` | Unit/integration test runner | Development | Verified (`>=3.10`) | `uv sync` | Never run against production DB/storage. |
| `pytest-asyncio` | `1.5.0` | Async test execution support | Development | Verified (`>=3.10`) | `uv sync` | Configure strict/auto mode explicitly when test suite is added. |
| `pytest-cov` | `7.1.0` | Test coverage reporting | Development | Verified (`>=3.9`) | `uv sync` | Enforce coverage on security/integrity paths. |
| `httpx` | `0.29.0` | Async HTTP client for FastAPI integration tests | Development | Verified (`>=3.10`) | `uv sync` | Candidate for promotion to production when `threat_intel` outbound HTTP is implemented. |
| `ruff` | `0.17.8` | Linting and code formatting | Development | Verified (`>=3.7`, binary) | `uv sync` | Enable security (`S`), import-order, and bugbear rules in config milestone. |
| `mypy` | `2.5.0` | Static type checking (compiled) | Development | Verified (`>=3.10`) | `uv sync` | Enable strict checks aligned with `docs/DEVELOPMENT_STANDARDS.md`. |
| `boto3-stubs` (`[s3]`) | `1.45.10` | Type stubs for `boto3` S3 APIs | Development | Verified (`>=3.9`) | `uv sync` | Dev-only static typing aid (`mypy-boto3-s3==1.45.0`). |

### 2.3 Key Transitive Backend Packages (Locked in `uv.lock`)

Notable locked transitive dependencies include: `argon2-cffi==25.1.0`, `argon2-cffi-bindings==26.2.0`, `botocore==1.45.10`, `botocore-stubs==1.43.126`, `certifi==2026.11.20`, `cffi==2.1.1`, `coverage==7.18.1`, `greenlet==3.5.6`, `httpcore==1.0.9`, `httptools==0.9.0`, `mypy-boto3-s3==1.45.0`, `opentelemetry-api==1.46.2`, `psycopg-binary==3.3.11`, `psycopg-pool==3.3.4`, `pydantic-core==2.50.5`, `python-dotenv==1.2.5`, `pyyaml==6.0.5`, `s3transfer==0.19.5`, `starlette==1.11.2`, `types-s3transfer==0.19.3`, `urllib3==2.8.1`, `uvloop==0.24.0`, `watchfiles==1.3.0`, `websockets==17.4`.

*(Full locked graph and hashes are maintained in `uv.lock`. Minor observation: importing `argon2.__version__` emits a `DeprecationWarning` recommending `importlib.metadata`; does not affect `pwdlib` runtime.)*

### 2.4 Backend Security Audit

- Executed `uv export --frozen --no-hashes --format requirements-txt | uvx pip-audit -r /dev/stdin` (both full `uv.lock` and `--no-dev` production-only): **`No known vulnerabilities found`**.
- `pip-audit` remains uninstalled from `.venv` and `pyproject.toml` (invoked ephemerally via `uvx`); CI vulnerability scanning (e.g., `pip-audit`, Trivy, or OSV-Scanner) should still be wired into automated pipelines before production deployment.

---

## 3. Frontend Dependencies (`frontend/package.json` / `frontend/package-lock.json`)

- **Manifest & Lockfile:** `frontend/package.json`, `frontend/package-lock.json` (553 lockfile entries including optional platform-specific packages; 463 packages installed on Linux `x86_64`).
- **Engine Constraints:** `node >= 26.0.0`, `npm >= 11.0.0`.
- **Verification:** `npm install` + `npm prune` (removed 2 extraneous packages left by an earlier timed-out install: `ajv@8.21.0`, `fast-uri@3.1.9`); `npm ci --dry-run --ignore-scripts --no-audit --no-fund` reported `up to date`; `npm ls --all` passed with zero errors; `npm audit --audit-level=low` reported **`found 0 vulnerabilities`**.

### 3.1 Direct Production Dependencies

| Package | Exact Installed Version | Purpose | Class | Node 26 Compat | Install Method | Security Considerations |
| --- | --- | --- | --- | --- | --- | --- |
| `next` | `16.5.3` | Web UI framework & dedicated BFF runtime (ADR-002, approved exact version) | Production | Verified (`>=20.9.0`) | `npm install` | BFF routes must validate auth/CSRF/origin, enforce timeouts, and never expose backend tokens or topology. |
| `react` | `19.3.1` | Core UI library required by Next.js 16 | Production | Verified | `npm install` | Keep synchronized with `react-dom`. Avoid `dangerouslySetInnerHTML` with untrusted forensic content. |
| `react-dom` | `19.3.1` | React DOM renderer | Production | Verified | `npm install` | Matches `react@19.3.1` exactly. |
| `zod` | `4.6.7` | Runtime schema validation for API/BFF boundaries & forms | Production | Verified | `npm install` | Validate all untrusted client/BFF inputs and FastAPI error shapes strictly. |
| `openapi-fetch` | `0.17.0` | Type-safe fetch client paired with generated FastAPI OpenAPI types | Production | Verified | `npm install` | Use server-side inside BFF (`server-only`) when calling internal FastAPI endpoints. |
| `react-hook-form` | `7.94.0` | Lightweight, type-safe form state management | Production | Verified | `npm install` | Client-side validation is UX only; server must re-validate everything. |
| `@hookform/resolvers` | `7.1.1` | Bridges `zod` schemas (`^4.0.0` supported) with `react-hook-form` | Production | Verified | `npm install` | Verified peer support for both `zod@^4` and `react-hook-form@^7`. |
| `server-only` | `0.0.1` | Compile-time guardrail preventing server/BFF modules from leaking into Client Components | Production | Verified | `npm install` | Import in BFF API client, session, and secret-reading modules. |

### 3.2 Direct Development Dependencies

| Package | Exact Installed Version | Purpose | Class | Node 26 Compat | Install Method | Known Limitations / Notes |
| --- | --- | --- | --- | --- | --- | --- |
| `typescript` | `5.9.3` | Type checker (future `strict: true` setup) | Development | Verified | `npm install` | **Intentionally pinned to `5.9.3`** (latest registry version is `7.1.2`) because `eslint-config-next@16.5.3` requires `>=4.8.4 <6.1.0` and `openapi-typescript@7.13.0` requires `^5.x`. |
| `@types/node` | `26.6.12` | Node.js 26 TypeScript definitions | Development | Verified | `npm install` | Matches Node `26.15.1` runtime. |
| `@types/react` | `19.3.4` | React 19 TypeScript definitions | Development | Verified | `npm install` | Matches React `19.3.x`. |
| `@types/react-dom` | `19.3.0` | React DOM 19 TypeScript definitions | Development | Verified | `npm install` | Matches React DOM `19.3.x`. |
| `eslint` | `9.39.5` | JavaScript/TypeScript linter | Development | Verified (`>=24`) | `npm install` | **Intentionally pinned to `9.39.5`** (emits deprecation warning) because `eslint-config-next@16.5.3` bundles `eslint-plugin-react@7.37.5`, `eslint-plugin-jsx-a11y`, and `eslint-plugin-import`, whose peer ranges cap at ESLint 9. Re-evaluate upgrading to ESLint 10 once `eslint-config-next` updates those plugins. |
| `eslint-config-next` | `16.5.3` | Official Next.js ESLint config | Development | Verified | `npm install` | Aligned with `next@16.5.3`. Config file deferred to app scaffold milestone. |
| `prettier` | `3.10.3` | Code formatter | Development | Verified | `npm install` | Config file deferred to app scaffold milestone. |
| `openapi-typescript` | `7.13.0` | Generates TypeScript types from FastAPI OpenAPI spec | Development | Verified | `npm install` | Requires `typescript@^5.x`. |
| `vitest` | `5.1.2` | Frontend unit/integration test runner | Development | Verified (`>=26.0.0`) | `npm install` | Config file deferred to app scaffold milestone. |
| `@vitest/coverage-v8` | `5.1.2` | V8 code coverage provider for Vitest | Development | Verified | `npm install` | Aligned with `vitest@5.1.2`. |
| `@vitejs/plugin-react` | `6.4.0` | React transform plugin for Vitest | Development | Verified (`>=22.12.0`) | `npm install` | Uses Vite 8 transitive peer. |
| `jsdom` | `31.3.0` | DOM environment for component tests | Development | Verified (`>=26.0.0`) | `npm install` | Used by Vitest for UI tests. |
| `@testing-library/dom` | `10.4.2` | Explicit DOM testing peer required by React/jest-dom/user-event | Development | Verified | `npm install` | Matches peer constraint `>=10 <11`. |
| `@testing-library/react` | `16.3.3` | React 19 component testing utilities | Development | Verified | `npm install` | Supports `react@^19.0.0`. |
| `@testing-library/jest-dom` | `8.0.0` | DOM assertion matchers for Vitest 5 | Development | Verified | `npm install` | Requires `vitest >=5 <6`. |
| `@testing-library/user-event` | `14.6.15` | Realistic user interaction simulation in tests | Development | Verified | `npm install` | Compatible with `@testing-library/dom@10.x`. |

---

## 4. Infrastructure Dependencies & Status

Per ADR-003 and ADR-004, runtime infrastructure services must be **containerized** (no host-based PostgreSQL, Redis, or SeaweedFS servers were installed; verified no listeners on ports `5432`, `6379`, or `8333`).

| Service | Approved Role | Current Status |
| --- | --- | --- |
| **PostgreSQL 18** | Transactional database (`infra/postgres/` contains `.gitkeep` only) | **Not yet configured / started** (Milestone 0.6 / Infrastructure). |
| **Redis** | Asynchronous worker coordination (`infra/redis/` contains `.gitkeep` only) | **Not yet configured / started** (Milestone 0.6 / Infrastructure). |
| **SeaweedFS** (candidate) | S3-compatible object storage (`infra/seaweedfs/` contains `.gitkeep` only) | **Candidate only — Object Lock PoC NOT YET EXECUTED.** Must NOT be described as production-approved or WORM-verified until all 7 PoC tests pass. |

---

## 5. Key Dependency-Management Decisions

1. **Database Driver Fix in `.env.example` (ADR-003):** Replaced inconsistent `postgresql+asyncpg://...` with `postgresql+psycopg://...`. Verified against SQLAlchemy `2.1.10` + Psycopg `3.3.11`: `create_async_engine("postgresql+psycopg://...")` resolves to `dialect=postgresql`, `driver=psycopg`, `is_async=True`. Explicit `postgresql+psycopg_async://` is also supported when forcing async mode. No ADR was modified.
2. **`uv` + Existing `.venv` Preservation:** Installed `uv 0.14.0` at user level and synced with `uv sync --inexact --python .venv/bin/python --no-python-downloads`. The pre-existing `.venv` inode (`51834`) and `pip 25.1.1` were preserved intact.
3. **`psycopg[binary,pool]` vs `psycopg[c]`:** Host has neither `gcc` nor `libpq`, so `[binary,pool]` provides working pre-compiled wheels for development. Revisit `psycopg[c]` in Docker production builds for OS-managed `libpq`/OpenSSL patching.
4. **No `types-redis`:** Verified `redis 8.2.1` ships `py.typed: True`. PyPI's `types-redis` is stale (`4.6.0.20241004`), so it was intentionally excluded.
5. **Modern Auth Primitives (`pwdlib[argon2]` + `pyjwt[crypto]`):** Replaced deprecated/problematic `passlib` and `python-jose` patterns per current FastAPI guidance.
6. **Frontend Pinning (`typescript@5.9.3` & `eslint@9.39.5`):** Avoided peer-dependency conflicts with `eslint-config-next@16.5.3` and `openapi-typescript@7.13.0` without resorting to `--legacy-peer-deps`.
7. **Timed-Out `npm install` Cleanup:** After an initial `npm install` timed out (`ETIMEDOUT`), the retry succeeded (`added 465 packages`) but left two extraneous packages (`ajv@8.21.0`, `fast-uri@3.1.9`). Running `npm prune --no-audit --no-fund` removed both, leaving `node_modules` strictly aligned with `frontend/package-lock.json` (verified via `npm ci --dry-run --ignore-scripts` reporting `up to date` and `npm ls --all` succeeding).
8. **`.python-version` Restoration:** `.python-version` was found containing only a single newline (1 byte, mtime `2026-12-30T13:08Z`) instead of `3.14.4`. Restored to `3.14.4\n` to match `.venv` and the approved runtime declaration.

---

## 6. Deferred Dependencies

| Dependency / Category | Reason Deferred |
| --- | --- |
| `email-validator` | Needed only if IAM Pydantic DTOs adopt `EmailStr`. |
| `pip-audit` / Python CVE scanner | Deferred to CI/security-tooling setup milestone. |
| Background worker framework (e.g., ARQ / Celery / Taskiq / custom Redis Streams) | Architecture decision pending worker implementation milestone; `redis>=8.2.1` is already installed. |
| Forensic parsers & sandbox tooling (e.g., Volatility, Sleuth Kit, YARA) | Deferred to Digital Forensics module milestone; must run in restricted isolated environments on verified copies only. |
| Playwright / E2E test harness | Deferred to E2E integration milestone (`tests/e2e/`). |
| UI component library & styling framework (e.g., Tailwind CSS / component kit) | Not specified or approved yet; avoid introducing large UI/state libraries without documented requirements. |
| Database observability / OpenTelemetry exporter | Deferred to monitoring milestone (`opentelemetry-api` is already present transitively). |
| `tsconfig.json`, `eslint.config.*`, `next.config.*`, `vitest.config.*`, `ruff` / `mypy` config in `pyproject.toml` | Deferred to application/tooling scaffold milestone (this milestone is dependency preparation only). |
| Docker Compose definitions & SeaweedFS Object Lock PoC scripts | Deferred to Infrastructure & Storage PoC milestone (Milestone 0.6). |
