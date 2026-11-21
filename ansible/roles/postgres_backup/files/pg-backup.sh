#!/usr/bin/env bash
# Dump every non-template database (custom format) plus global objects from the
# PostgreSQL container, then delete dumps older than KEEP_DAYS.
# Configuration: /etc/homelab/postgres-backup.env
set -euo pipefail
umask 077

CONFIG="${BACKUP_CONFIG:-/etc/homelab/postgres-backup.env}"
# shellcheck source=/dev/null
source "$CONFIG"

stamp="$(date +%Y-%m-%d_%H%M%S)"
target="${BACKUP_DIR}/${stamp}"
mkdir -p "$target"

pg() { docker exec -i "$PG_CONTAINER" "$@"; }

databases=()
while IFS= read -r db; do
  databases+=("$db")
done < <(
  pg psql -U "$PG_USER" -d postgres -At \
    -c "SELECT datname FROM pg_database WHERE NOT datistemplate AND datname <> 'postgres'"
)

pg pg_dumpall -U "$PG_USER" --globals-only | gzip > "${target}/globals.sql.gz"

for db in "${databases[@]}"; do
  pg pg_dump -U "$PG_USER" --format=custom "$db" > "${target}/${db}.dump"
  # A dump that pg_restore cannot list is not a backup.
  pg pg_restore --list < "${target}/${db}.dump" >/dev/null
done

find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -mtime "+${KEEP_DAYS}" -exec rm -rf {} +

echo "pg-backup: ${#databases[@]} database(s) written to ${target}"
