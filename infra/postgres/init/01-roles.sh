#!/usr/bin/env bash
set -euo pipefail

# Bootstrap least-privilege PostgreSQL 18 roles for SENTINEL X.
# Executed once on initial database creation by the official postgres entrypoint.

: "${POSTGRES_DB:?POSTGRES_DB must be set}"
: "${POSTGRES_USER:?POSTGRES_USER must be set}"
: "${POSTGRES_MIGRATOR_USER:?POSTGRES_MIGRATOR_USER must be set}"
: "${POSTGRES_MIGRATOR_PASSWORD:?POSTGRES_MIGRATOR_PASSWORD must be set}"
: "${POSTGRES_APP_USER:?POSTGRES_APP_USER must be set}"
: "${POSTGRES_APP_PASSWORD:?POSTGRES_APP_PASSWORD must be set}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v migrator_user="$POSTGRES_MIGRATOR_USER" \
  -v migrator_pass="$POSTGRES_MIGRATOR_PASSWORD" \
  -v app_user="$POSTGRES_APP_USER" \
  -v app_pass="$POSTGRES_APP_PASSWORD" \
  -v db_name="$POSTGRES_DB" <<'EOSQL'
-- 1. Create privileged migration role (non-superuser, owns application schemas)
SELECT format(
  'CREATE ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD %L',
  :'migrator_user',
  :'migrator_pass'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'migrator_user')\gexec

-- 2. Create least-privilege runtime application role (non-superuser, no DDL)
SELECT format(
  'CREATE ROLE %I WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD %L',
  :'app_user',
  :'app_pass'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'app_user')\gexec

-- 3. Lock down database-level access
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', :'db_name')\gexec
SELECT format('GRANT CONNECT, CREATE ON DATABASE %I TO %I', :'db_name', :'migrator_user')\gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', :'db_name', :'app_user')\gexec

-- 4. Lock down public schema and assign ownership to migrator
REVOKE ALL ON SCHEMA public FROM PUBLIC;
SELECT format('ALTER SCHEMA public OWNER TO %I', :'migrator_user')\gexec
SELECT format('GRANT USAGE ON SCHEMA public TO %I', :'app_user')\gexec

-- Default privileges for tables/sequences created by migrator in public schema
SELECT format(
  'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO %I',
  :'migrator_user',
  :'app_user'
)\gexec
SELECT format(
  'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO %I',
  :'migrator_user',
  :'app_user'
)\gexec

-- 5. Dedicated audit schema: runtime role receives SELECT and INSERT ONLY (no UPDATE/DELETE/TRUNCATE)
SELECT format('CREATE SCHEMA IF NOT EXISTS audit AUTHORIZATION %I', :'migrator_user')\gexec
REVOKE ALL ON SCHEMA audit FROM PUBLIC;
SELECT format('GRANT USAGE ON SCHEMA audit TO %I', :'app_user')\gexec

SELECT format(
  'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA audit GRANT SELECT, INSERT ON TABLES TO %I',
  :'migrator_user',
  :'app_user'
)\gexec
SELECT format(
  'ALTER DEFAULT PRIVILEGES FOR ROLE %I IN SCHEMA audit GRANT USAGE, SELECT ON SEQUENCES TO %I',
  :'migrator_user',
  :'app_user'
)\gexec

-- 6. Revoke default PUBLIC EXECUTE on future functions created by migrator
SELECT format(
  'ALTER DEFAULT PRIVILEGES FOR ROLE %I REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC',
  :'migrator_user'
)\gexec
EOSQL
