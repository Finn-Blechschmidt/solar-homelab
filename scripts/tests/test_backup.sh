#!/usr/bin/env bash
# Test the backup scripts against a real PostgreSQL container: backup, snapshots,
# restore test, and the copy to a second machine (with a simulated ssh).
# Needs Linux with Docker and rsync. On macOS:
#   docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v "$PWD:$PWD" -w "$PWD" \
#     debian:trixie-slim sh -c 'apt-get -qq update && apt-get -qq install -y docker-cli rsync \
#     >/dev/null && scripts/tests/test_backup.sh'
set -euo pipefail
cd "$(dirname "$0")/../.."

repo="$PWD"
role="$repo/ansible/roles/postgres_backup/files"
work="$(mktemp -d)"
container="homelab-backup-test-$$"
export BACKUP_CONFIG="$work/config" STATE_DIRECTORY="$work/state" RESTORE_CONTAINER="$container-restore"
trap 'docker rm -f -v "$container" >/dev/null 2>&1 || true; rm -rf "$work"' EXIT

ok() { echo "ok: $*"; }
die() {
  echo "FAILED: $*" >&2
  exit 1
}
must_fail() {
  local expected="$1" output
  shift
  if output="$("$@" 2>&1)"; then die "should have failed: $*"; fi
  [[ "$output" == *"$expected"* ]] || die "unexpected message: $output"
}
newest() { find "$1" -mindepth 1 -maxdepth 1 -type d -name '20*' | sort | tail -n 1; }
count() { find "$1" -mindepth 1 -maxdepth 1 -type d -name '20*' | wc -l; }
sql() { docker exec -i "$container" psql -q -At -v ON_ERROR_STOP=1 -U postgres "$@"; }

mkdir -p "$work"/{backups,state,documents/media,target,bin}
cat > "$BACKUP_CONFIG" <<CONFIG
PG_CONTAINER=$container
PG_USER=postgres
BACKUP_DIR=$work/backups
KEEP_DAYS=14
FILE_DIRS=($work/documents)
SYNC_TARGET=backup@gpu-server:$work/target
SYNC_KEEP_DAYS=90
SYNC_ALERT_DAYS=4
CONFIG

docker run -d --name "$container" -e POSTGRES_PASSWORD=test -e TIMEBLOCKING_DB_PASSWORD=test1 \
  -e JOBS_DB_PASSWORD="it's" -e DOCUMENTS_DB_PASSWORD=test3 \
  -v "$repo/compose/minipc/postgres/init:/docker-entrypoint-initdb.d:ro" \
  -v "$repo/compose/minipc/postgres/bin/create-app-database:/usr/local/bin/create-app-database:ro" \
  postgres:17-alpine >/dev/null
for _ in $(seq 60); do
  ! docker exec "$container" pg_isready -q -h 127.0.0.1 -U postgres || break
  sleep 1
done
echo "test4" | docker exec -i "$container" create-app-database later
[[ "$(sql -c "SELECT string_agg(datname, ' ' ORDER BY datname) FROM pg_database WHERE NOT datistemplate")" \
  == "documents jobs later postgres timeblocking" ]] || die "databases are missing"
docker exec -e PGPASSWORD="it's" "$container" psql -q -h "$(docker exec "$container" hostname)" \
  -U jobs -d jobs -c 'CREATE TABLE job (id int PRIMARY KEY); INSERT INTO job VALUES (1), (2)'
must_fail "permission denied" docker exec -e PGPASSWORD=test4 "$container" \
  psql -h "$(docker exec "$container" hostname)" -U later -d jobs -c 'SELECT 1'
sql -d later -c 'CREATE EXTENSION btree_gist; CREATE TABLE stay (room int, during daterange,
  EXCLUDE USING gist (room WITH =, during WITH &&))'
ok "one database and role per application"

echo one > "$work/documents/media/one.pdf"
echo two > "$work/documents/media/two with space.pdf"
"$role/pg-backup.sh"
first="$(newest "$work/backups")"
sleep 1
echo changed > "$work/documents/media/one.pdf"
"$role/pg-backup.sh"
second="$(newest "$work/backups")"
media="files$work/documents/media"
[[ "$first" != "$second" && "$(<"$first/$media/one.pdf")" == one ]] || die "old snapshot was changed"
[[ "$(<"$second/$media/one.pdf")" == changed ]] || die "new snapshot is not current"
[[ "$first/$media/two with space.pdf" -ef "$second/$media/two with space.pdf" ]] ||
  die "unchanged file was copied again"
ok "snapshots share unchanged files"

"$role/pg-restore-test.sh"
ok "backup can be restored"

sed 's/^SYNC_TARGET=.*/SYNC_TARGET=/' "$BACKUP_CONFIG" > "$work/no-target"
must_fail "not configured" env BACKUP_CONFIG="$work/no-target" "$role/pg-backup-sync.sh"
cat > "$work/bin/ssh" <<'SSH'
#!/usr/bin/env bash
[[ -z "${TARGET_OFF:-}" ]] || exit 255
while [[ "$1" == -* ]]; do shift 2; done
shift
exec sh -c "$*"
SSH
chmod +x "$work/bin/ssh"
export PATH="$work/bin:$PATH"
rm -rf "$work"/state/*
mkdir "$work/target/2020-01-01_000000" "$work/target/2026-01-01_000000"
touch -d '100 days ago' "$work/target/2020-01-01_000000"
"$role/pg-backup-sync.sh"
[[ "$(count "$work/target")" == 3 && ! -d "$work/target/2020-01-01_000000" ]] ||
  die "wrong backups on the target"
target_second="$work/target/${second##*/}"
[[ "$work/target/${first##*/}/$media/two with space.pdf" -ef "$target_second/$media/two with space.pdf" ]] ||
  die "copy lost the hard links"
ok "copy is complete and keeps older backups"

TARGET_OFF=1 "$role/pg-backup-sync.sh"
rm "$work/state/synced"
TARGET_OFF=1 "$role/pg-backup-sync.sh"
touch -d '6 days ago' "$first"
must_fail "no copy for more than" env TARGET_OFF=1 "$role/pg-backup-sync.sh"
TARGET_OFF=1 "$role/pg-backup-sync.sh"
ok "sleeping target is reported only when overdue, once a day"

echo x >> "$second/jobs.dump"
must_fail "checksums do not match" "$role/pg-restore-test.sh"
touch -d '3 days ago' "$second"
must_fail "too old" "$role/pg-restore-test.sh"
ok "damaged and old backups are noticed"

touch -d '20 days ago' "$first"
mv "$work/documents" "$work/moved"
must_fail "does not exist" "$role/pg-backup.sh"
[[ "$(count "$work/backups")" == 2 ]] || die "a failed backup changed the others"
mv "$work/moved" "$work/documents"
sleep 1
"$role/pg-backup.sh"
[[ ! -d "$first" && "$(count "$work/backups")" == 2 ]] || die "old backup was not deleted"
"$role/pg-restore-test.sh" >/dev/null
[[ -z "$(docker ps -aq --filter "name=$RESTORE_CONTAINER")" ]] || die "test container is left over"
ok "failed runs leave nothing behind, old backups are deleted"
