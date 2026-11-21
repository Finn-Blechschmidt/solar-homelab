#!/usr/bin/env bash
# Runs once, when the PostgreSQL data directory is first initialised.
# Creates one database and one least-privilege role per application.
set -euo pipefail

create_app_database() {
  local name="$1" password="$2"
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
    -v app_name="$name" -v app_password="$password" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'app_name', :'app_password') \gexec
SELECT format('CREATE DATABASE %I OWNER %I', :'app_name', :'app_name') \gexec
SELECT format('REVOKE ALL ON DATABASE %I FROM PUBLIC', :'app_name') \gexec
SQL
}

create_app_database timeblocking "$TIMEBLOCKING_DB_PASSWORD"
create_app_database jobs "$JOBS_DB_PASSWORD"
