#!/usr/bin/env bash
# Prove that the newest backup can be restored: check the checksums, load every
# dump into a throw-away PostgreSQL container without network, and count tables
# and files. The running database is not touched.
set -euo pipefail

CONFIG="${BACKUP_CONFIG:-/etc/homelab/postgres-backup.env}"
# shellcheck source=/dev/null
source "$CONFIG"

fail() {
  echo "pg-restore-test: $*" >&2
  exit 1
}

latest="$(find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '20*' | sort | tail -n 1)"
[[ -n "$latest" ]] || fail "no backup in ${BACKUP_DIR}"
[[ -z "$(find "$latest" -maxdepth 0 -mtime +1)" ]] || fail "newest backup is too old: ${latest}"
cd "$latest"
sha256sum --check --quiet SHA256SUMS || fail "checksums do not match"

files="$(find files -type f | wc -l | tr -d ' ')"
[[ "$files" == "$(<FILE_COUNT)" ]] || fail "${files} files instead of $(<FILE_COUNT)"

name="${RESTORE_CONTAINER:-pg-restore-test}"
image="$(docker inspect --format '{{.Config.Image}}' "$PG_CONTAINER")"
cleanup() { docker rm --force --volumes "$name" >/dev/null 2>&1 || true; }
trap cleanup EXIT
cleanup
docker run --detach --name "$name" --network none --memory 1g \
  --env POSTGRES_USER="$PG_USER" --env POSTGRES_HOST_AUTH_METHOD=trust "$image" >/dev/null

# -h: the temporary server of the init phase listens on the socket only.
pg() { docker exec -i "$name" "$@"; }
for _ in $(seq 60); do
  ! pg pg_isready -q -h 127.0.0.1 -U "$PG_USER" || break
  sleep 1
done
pg pg_isready -q -h 127.0.0.1 -U "$PG_USER" || fail "test server did not start"

# The superuser exists already, every other role comes from the backup.
gunzip --stdout globals.sql.gz | grep -vxF "CREATE ROLE ${PG_USER};" |
  pg psql -q -v ON_ERROR_STOP=1 -U "$PG_USER" -d postgres >/dev/null

for dump in *.dump; do
  db="${dump%.dump}"
  pg createdb -U "$PG_USER" "$db"
  pg pg_restore --exit-on-error -U "$PG_USER" -d "$db" < "$dump" || fail "cannot restore ${db}"
  expected="$(pg pg_restore --list < "$dump" | grep -c ' TABLE DATA ' || true)"
  restored="$(pg psql -U "$PG_USER" -d "$db" -At -c "SELECT count(*) FROM pg_class c
    JOIN pg_namespace n ON n.oid = relnamespace WHERE relkind = 'r'
    AND nspname NOT IN ('pg_catalog', 'information_schema')")"
  [[ "$restored" -ge "$expected" ]] || fail "${db}: ${restored} of ${expected} tables restored"
  echo "pg-restore-test: ${db}: ${restored} tables restored"
done
echo "pg-restore-test: ${latest##*/} is usable, ${files} files"
