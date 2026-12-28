#!/usr/bin/env bash
# Nightly backup: every database (custom format), the global objects, and the
# directories in FILE_DIRS. Backups older than KEEP_DAYS are deleted afterwards.
# Configuration: /etc/homelab/postgres-backup.env
set -euo pipefail
umask 077

CONFIG="${BACKUP_CONFIG:-/etc/homelab/postgres-backup.env}"
# shellcheck source=/dev/null
source "$CONFIG"

stamp="$(date +%Y-%m-%d_%H%M%S)"
previous="$(find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '20*' | sort | tail -n 1)"

# An interrupted run never looks like a finished backup.
target="${BACKUP_DIR}/.partial"
rm -rf "$target"
mkdir -p "$target"

pg() { docker exec -i "$PG_CONTAINER" "$@"; }

databases=()
while IFS= read -r db; do
  databases+=("$db")
done < <(
  pg psql -U "$PG_USER" -d postgres -At \
    -c "SELECT datname FROM pg_database WHERE NOT datistemplate AND datname <> 'postgres'"
)
if [[ ${#databases[@]} -eq 0 ]]; then
  echo "pg-backup: no database found in container ${PG_CONTAINER}" >&2
  exit 1
fi

pg pg_dumpall -U "$PG_USER" --globals-only | gzip > "${target}/globals.sql.gz"

for db in "${databases[@]}"; do
  pg pg_dump -U "$PG_USER" --format=custom "$db" > "${target}/${db}.dump"
  # A dump that pg_restore cannot list is not a backup.
  pg pg_restore --list < "${target}/${db}.dump" >/dev/null
done

# Files after the databases: a document added in between is then only unknown to
# the database, instead of missing on disk. Unchanged files are hard links to the
# previous backup and take no extra space.
mkdir "${target}/files"
for dir in "${FILE_DIRS[@]}"; do
  if [[ ! -d "$dir" ]]; then
    echo "pg-backup: directory ${dir} does not exist" >&2
    exit 1
  fi
  mkdir -p "${target}/files${dir}"
  rsync --archive ${previous:+"--link-dest=${previous}/files${dir}"} \
    "${dir}/" "${target}/files${dir}/"
done

(
  cd "$target"
  find files -type f | wc -l | tr -d ' ' > FILE_COUNT
  sha256sum -- *.dump globals.sql.gz FILE_COUNT > SHA256SUMS
)
mv "$target" "${BACKUP_DIR}/${stamp}"

find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '20*' -mtime "+${KEEP_DAYS}" \
  -exec rm -rf {} +

echo "pg-backup: ${#databases[@]} database(s) and ${#FILE_DIRS[@]} directories written to ${BACKUP_DIR}/${stamp}"
