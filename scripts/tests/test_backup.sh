#!/usr/bin/env bash
# Test the backup scripts against a real PostgreSQL container: backup, snapshots,
# restore test, and the encrypted copy to a second machine (with a simulated ssh) and to a disk.
# Needs Linux with Docker, rsync, restic and openssh-sftp-server, e.g. the test VM. On macOS:
#   docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v "$PWD:$PWD" -w "$PWD" \
#     debian:trixie-slim sh -c 'apt-get -qq update && apt-get -qq install -y docker-cli rsync \
#     restic openssh-sftp-server >/dev/null && scripts/tests/test_backup.sh'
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

mkdir -p "$work"/{backups,state,documents/media,bin}
cat > "$BACKUP_CONFIG" <<CONFIG
PG_CONTAINER=$container
PG_USER=postgres
BACKUP_DIR=$work/backups
KEEP_DAYS=14
FILE_DIRS=($work/documents)
COPY_REPOSITORY=sftp:backup@gpu-server:$work/target
COPY_PASSWORD_FILE=$work/password
COPY_NAME=minipc
COPY_KEEP_DAYS=90
COPY_ALERT_DAYS=4
CONFIG

docker run -d --name "$container" -e POSTGRES_PASSWORD=test -e TIMEBLOCKING_DB_PASSWORD=test1 \
  -e JOBS_DB_PASSWORD="it's" -e DOCUMENTS_DB_PASSWORD=test3 -e LOGIN_DB_PASSWORD=test5 \
  -v "$repo/compose/minipc/postgres/init:/docker-entrypoint-initdb.d:ro" \
  -v "$repo/compose/minipc/postgres/bin/create-app-database:/usr/local/bin/create-app-database:ro" \
  postgres:17-alpine >/dev/null
for _ in $(seq 60); do
  [[ -n "$(docker ps -q --filter "name=^$container$")" ]] || die "PostgreSQL stopped: $(docker logs "$container" 2>&1 | tail -n 2)"
  ! docker exec "$container" pg_isready -q -h 127.0.0.1 -U postgres || break
  sleep 1
done
echo "test4" | docker exec -i "$container" create-app-database later
[[ "$(sql -c "SELECT string_agg(datname, ' ' ORDER BY datname) FROM pg_database WHERE NOT datistemplate")" \
  == "documents jobs later login postgres timeblocking" ]] || die "databases are missing"
docker exec -e PGPASSWORD="it's" "$container" psql -q -h "$(docker exec "$container" hostname)" \
  -U jobs -d jobs -c 'CREATE TABLE job (id int PRIMARY KEY); INSERT INTO job VALUES (1), (2)'
must_fail "permission denied" docker exec -e PGPASSWORD=test4 "$container" \
  psql -h "$(docker exec "$container" hostname)" -U later -d jobs -c 'SELECT 1'
sql -d later -c 'CREATE EXTENSION btree_gist; CREATE TABLE stay (room int, during daterange,
  EXCLUDE USING gist (room WITH =, during WITH &&))'
ok "one database and role per application"

echo one > "$work/documents/media/one.pdf"
echo "text of a contract" > "$work/documents/media/two with space.pdf"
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

sync="$role/pg-backup-sync.sh"
sed 's/^COPY_REPOSITORY=.*/COPY_REPOSITORY=/' "$BACKUP_CONFIG" > "$work/no-target"
must_fail "the target must be" env BACKUP_CONFIG="$work/no-target" "$sync"
must_fail "no password" "$sync"
echo "only for this test" > "$work/password"
cat > "$work/bin/ssh" <<'SSH'
#!/usr/bin/env bash
[[ -z "${TARGET_OFF:-}" ]] || exit 255
exec /usr/lib/openssh/sftp-server
SSH
chmod +x "$work/bin/ssh"
export PATH="$work/bin:$PATH"
rm -rf "$work"/state/*

copies() { restic --quiet --no-cache --repo "$1" --password-file "$work/password" "${@:2}"; }
number_of_copies() { copies "$1" snapshots --json | grep -o '"short_id"' | wc -l; }

"$sync"
[[ "$(number_of_copies "$work/target")" == 1 ]] || die "no copy on the target"
copies "$work/target" restore latest --target "$work/restored"
diff -r "$second" "$work/restored$second" || die "the copy differs"
! grep -rqa -e "text of a contract" -e "two with space" -e "CREATE" "$work/target" ||
  die "the copy is readable without the password"
"$sync"
[[ "$(number_of_copies "$work/target")" == 1 ]] || die "the same backup was copied twice"
ok "copy is complete, encrypted, and made once"

copies "$work/target" backup --host minipc --tag nightly --time "2020-01-01 00:00:00" "$first"
rm "$work/state/synced"
"$sync"
[[ "$(number_of_copies "$work/target")" == 2 ]] || die "the copy of 2020 should be gone"
ok "old copies are deleted, recent ones stay"

must_fail "not a repository" "$sync" "$work/disk"
copies "$work/disk" init
"$sync" "$work/disk" >/dev/null
[[ "$(number_of_copies "$work/disk")" == 1 ]] || die "no copy on the disk"
ok "copy to an attached disk"

rm "$work/state/synced"
echo "something else" > "$work/password"
must_fail "wrong password" "$sync"
echo "only for this test" > "$work/password"
ok "a wrong password is an error at once"

TARGET_OFF=1 "$sync"
touch -d '6 days ago' "$first"
must_fail "no copy for more than" env TARGET_OFF=1 "$sync"
TARGET_OFF=1 "$sync"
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
