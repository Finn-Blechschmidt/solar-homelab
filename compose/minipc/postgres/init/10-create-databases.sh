#!/usr/bin/env bash
# Runs once, when the PostgreSQL data directory is first initialised.
# Later databases are created with the same command, see ../bin/create-app-database.
set -euo pipefail

create-app-database timeblocking <<<"$TIMEBLOCKING_DB_PASSWORD"
create-app-database jobs <<<"$JOBS_DB_PASSWORD"
create-app-database documents <<<"$DOCUMENTS_DB_PASSWORD"
create-app-database login <<<"$LOGIN_DB_PASSWORD"
