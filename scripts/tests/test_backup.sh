#!/usr/bin/env bash
# Test homelab-backup against a real PostgreSQL and a real rest-server with the options of
# compose/nas: backup, copy, a NAS that is late, off or full, damaged copies, attempts to delete
# them, and a complete restore into an empty system.
# Needs Linux with Docker, rsync, restic, jq, curl and cryptsetup, e.g. the test VM. On macOS:
#   docker run --rm -v /var/run/docker.sock:/var/run/docker.sock -v "$PWD:$PWD" -w "$PWD" \
#     debian:trixie-slim sh -c 'apt-get -qq update && apt-get -qq install -y docker-cli rsync \
#     restic jq curl cryptsetup-bin >/dev/null && scripts/tests/test_backup.sh'
set -euo pipefail
cd "$(dirname "$0")/../.."

repo="$PWD"
backup="$repo/ansible/roles/postgres_backup/files/homelab-backup.sh"
nas_file="$repo/compose/nas/docker-compose.yml"
work="$(mktemp -d)"
name="${TEST_PREFIX:-homelab-backup-test}-$RANDOM"
small="/dev/shm/$name"
container="$name-db" nas="$name-nas" volume="$name-nas" empty="$name-empty"
port=$((20000 + RANDOM % 20000))
export BACKUP_CONFIG="$work/config" STATE_DIRECTORY="$work/state" RESTORE_CONTAINER="$name-restore"
export COPY_POLL_SECONDS=1 DATABASE_WAIT_SECONDS=5
trap 'docker rm -f -v "$container" "$nas" "$empty" >/dev/null 2>&1 || true
  docker volume rm "$volume" >/dev/null 2>&1 || true; rm -rf "$work" "$small"' EXIT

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
status() { jq --raw-output ".$1" "$STATE_DIRECTORY/status.json"; }
set_config() { sed -i "s|^$1=.*|$1=$2|" "$BACKUP_CONFIG"; }

start_database() {
  docker run -d --name "$1" -e POSTGRES_PASSWORD=test -e TIMEBLOCKING_DB_PASSWORD=test1 \
    -e JOBS_DB_PASSWORD="it's" -e DOCUMENTS_DB_PASSWORD=test3 -e LOGIN_DB_PASSWORD=test5 \
    -v "$repo/compose/minipc/postgres/init:/docker-entrypoint-initdb.d:ro" \
    -v "$repo/compose/minipc/postgres/bin/create-app-database:/usr/local/bin/create-app-database:ro" \
    postgres:17-alpine >/dev/null
  for _ in $(seq 60); do
    [[ -n "$(docker ps -q --filter "name=^$1$")" ]] || die "PostgreSQL stopped: $(docker logs "$1" 2>&1 | tail -n 2)"
    ! docker exec "$1" pg_isready -q -h 127.0.0.1 -U postgres || break
    sleep 1
  done
}

# --- The NAS, with image and options from the compose file ---

nas_image="$(sed -n 's/^ *image: //p' "$nas_file")"
mapfile -t nas_options < <(sed -n 's/^ *- \(--[a-z-]*\(=[^ ]*\)\{0,1\}\).*/\1/p' "$nas_file")
[[ "${nas_options[*]}" == *--append-only*--private-repos*--max-size=* ]] || die "options missing: ${nas_options[*]}"
# In a container, this test shares its network with the NAS. On a host both use the one of the host.
network=host
! docker inspect "$HOSTNAME" >/dev/null 2>&1 || network="container:$HOSTNAME"
on_nas() { docker run --rm -i --user 0 --network none -v "$volume:/nas" "$nas_image" sh -c "$1"; }
start_nas() {
  docker rm -f "$nas" >/dev/null 2>&1 || true
  docker run -d --name "$nas" --network "$network" --user 1026:100 --read-only --cap-drop ALL \
    --security-opt no-new-privileges:true -v "$volume:/nas" -v "$volume:/server:ro" "$nas_image" \
    rest-server --listen="127.0.0.1:$port" "${nas_options[@]/--path=*/--path=/nas/copies}" "$@" >/dev/null
}
nas_ready() {
  for _ in $(seq 50); do
    ! curl -fs "http://127.0.0.1:$port/healthz" || return 0
    sleep 0.2
  done
  die "the NAS does not answer: $(docker logs "$nas" 2>&1 | tail -n 3)"
}
docker volume create "$volume" >/dev/null
on_nas 'mkdir /nas/copies && htpasswd -nbB minipc "only for this test" > /nas/htpasswd && chown -R 1026:100 /nas'

target="rest:http://127.0.0.1:$port/minipc/"
copies() {
  RESTIC_REST_USERNAME=minipc RESTIC_REST_PASSWORD="only for this test" \
    restic --quiet --no-cache --repo "$target" --password-file "$work/password" "$@"
}
number_of_copies() { copies snapshots --json | jq length; }

# --- Something worth saving ---

stack="$work/stacks/minipc"
mkdir -p "$work"/{backups,state,documents/media,bin,cache} "$stack"/{config,caddy/sites}
cat > "$BACKUP_CONFIG" <<CONFIG
PG_CONTAINER=$container
PG_USER=postgres
BACKUP_DIR=$work/backups
MOUNT_POINT=
KEEP_DAYS=14
MIN_FREE_MB=1
FILE_DIRS=($work/stacks $work/documents)
EXCLUDED_TABLES=(jobs.confidential_payloads)
LUKS_DEVICE=
COPY_REPOSITORY=
COPY_NAME=minipc
COPY_PASSWORD_FILE=$work/password
COPY_USER=minipc
COPY_LOGIN_FILE=$work/login
COPY_WAIT_SECONDS=2
DISK_KEEP_DAYS=90
RESTORE_TEST_DAYS=30
RESTORE_TEST_FILES=25
CONFIG
start_database "$container"
echo "test4" | docker exec -i "$container" create-app-database later >/dev/null
[[ "$(sql -c "SELECT string_agg(datname, ' ' ORDER BY datname) FROM pg_database WHERE NOT datistemplate")" \
  == "documents jobs later login postgres timeblocking" ]] || die "databases are missing"
docker exec -e PGPASSWORD="it's" "$container" psql -q -h "$(docker exec "$container" hostname)" \
  -U jobs -d jobs -c 'CREATE TABLE job (id int PRIMARY KEY); INSERT INTO job VALUES (1), (2);
    CREATE TABLE confidential_payloads (job int REFERENCES job, payload text);
    INSERT INTO confidential_payloads VALUES (1, $$nobody may read this$$)'
must_fail "permission denied" docker exec -e PGPASSWORD=test4 "$container" \
  psql -h "$(docker exec "$container" hostname)" -U later -d jobs -c 'SELECT 1'
sql -d later <<'SQL'
CREATE EXTENSION btree_gist;
CREATE TABLE stay (room int, during daterange, EXCLUDE USING gist (room WITH =, during WITH &&));
INSERT INTO stay VALUES (1, '[2026-01-01,2026-01-05)');
CREATE SCHEMA "Other schema";
CREATE TYPE mood AS ENUM ('good');
CREATE TABLE "Other schema"."it's ""odd""" (at timestamptz, n float8, b bytea, j jsonb, m mood, t text);
INSERT INTO "Other schema"."it's ""odd""" VALUES
  (now(), 0.1, '\x00ff', '{"a": [1, null]}', 'good', E'tab\tand\nnewline'), (NULL, NULL, NULL, NULL, NULL, NULL);
CREATE TABLE part (y int, v text) PARTITION BY LIST (y);
CREATE TABLE part_1 PARTITION OF part FOR VALUES IN (1);
INSERT INTO part VALUES (1, 'x');
SQL
ok "one database and role per application"

echo "SECRET=in the env file" > "$stack/.env"
echo "schedule" > "$stack/config/schedules.toml"
echo "own site" > "$stack/caddy/sites/own.caddy"
echo one > "$work/documents/media/one.pdf"
echo "text of a contract" > "$work/documents/media/two [a] \$with space.pdf"
truncate -s 20M "$work/disk.img"
echo -n "only for this test" | cryptsetup luksFormat --batch-mode --type luks2 --pbkdf pbkdf2 \
  --pbkdf-force-iterations 1000 "$work/disk.img" -
set_config LUKS_DEVICE "$work/disk.img"

# --- Local backup ---

"$backup" local
first="$(newest "$work/backups")"
sleep 1
echo changed > "$work/documents/media/one.pdf"
sql -d jobs -c 'INSERT INTO job SELECT generate_series(3, 5000)'
"$backup" local
second="$(newest "$work/backups")"
media="files$work/documents/media"
[[ "$first" != "$second" && "$(<"$first/$media/one.pdf")" == one ]] || die "old snapshot was changed"
[[ "$(<"$second/$media/one.pdf")" == changed ]] || die "new snapshot is not current"
[[ "$first/$media/two [a] \$with space.pdf" -ef "$second/$media/two [a] \$with space.pdf" ]] ||
  die "unchanged file was copied again"
[[ "$first/luks-header.img" -ef "$second/luks-header.img" ]] || die "unchanged header was stored again"
ok "snapshots share unchanged files"

for file in .env config/schedules.toml caddy/sites/own.caddy; do
  cmp "$stack/$file" "$second/files$stack/$file" || die "$file is missing"
done
cryptsetup open --test-passphrase --header "$second/luks-header.img" "$work/disk.img" \
  <<<"only for this test" 2>/dev/null ||
  echo -n "only for this test" | cryptsetup open --test-passphrase --header "$second/luks-header.img" "$work/disk.img" ||
  die "the saved LUKS header does not open the data"
! grep -rqa "nobody may read this" "$second" || die "confidential payloads are in the backup"
grep -q '^jobs public.job|5000|' "$second/ROWS" || die "wrong row count: $(cat "$second/ROWS")"
[[ "$(status local)" == "$(date --iso-8601=seconds -r "$second")" && "$(status copy)" == null ]] ||
  die "wrong status: $("$backup" status)"
ok "stack files and LUKS header are saved, confidential payloads are not"

"$backup" restore-test
[[ "$(status restore_test)" != null && -z "$(docker ps -aq --filter "name=$RESTORE_CONTAINER")" ]] ||
  die "no result, or the test container is left over"
ok "the local backup can be restored, all rows are the same"

# --- Copy to the NAS ---

set_config COPY_REPOSITORY "$target"
must_fail "no password for the copies" "$backup" copy
echo "only for this test" > "$work/password"
set_config COPY_REPOSITORY "sftp:backup@nas:/somewhere"
must_fail "the target must be" "$backup" copy
set_config COPY_REPOSITORY "rest:http://minipc:password@127.0.0.1:$port/minipc/"
must_fail "the target must be" "$backup" copy
set_config COPY_REPOSITORY "$target"
must_fail "no password for the NAS" "$backup" copy
echo "only for this test" > "$work/login"
rm -rf "$work"/state/*
sleep 1
"$backup" > "$work/log" 2>&1 || die "a NAS that is off is not an error: $(cat "$work/log")"
grep -q "did not answer" "$work/log" || die "$(cat "$work/log")"
[[ "$(status local)" != null && "$(status copy)" == null && "$(status last_error)" == null ]] ||
  die "wrong status: $("$backup" status)"
must_fail "does not answer" "$backup" copy
ok "NAS off: the local backup counts, the run ends normally"

set_config COPY_WAIT_SECONDS 60
sleep 1
"$backup" > "$work/log" 2>&1 &
run=$!
for _ in $(seq 100); do [[ "$(count "$work/backups")" -lt 4 ]] || break; sleep 0.1; done
sleep 4
must_fail "another run is active" "$backup" local
start_nas
wait "$run" || die "$(cat "$work/log")"
cat "$work/log"
third="$(newest "$work/backups")"
[[ "$(number_of_copies)" == 1 ]] || die "no copy on the NAS"
[[ "$(jq 'map(. == null)' -c <<<"$(jq '[.local, .copy, .copy_checked, .restore_test, .last_error]' \
  "$STATE_DIRECTORY/status.json")")" == "[false,false,false,false,true]" ]] || die "$("$backup" status)"
copies restore latest --target "$work/restored" >/dev/null
diff -r "$third" "$work/restored" || die "the copy differs"
ok "NAS that starts later: copied, checked, and restored from there"

on_nas 'find /nas/copies -type f -exec cat {} +' > "$work/raw"
[[ -s "$work/raw" ]] || die "nothing to look at"
! grep -qa -e "text of a contract" -e "with space" -e "CREATE" -e "in the env file" "$work/raw" ||
  die "the copy is readable without the password"
! docker logs "$nas" 2>&1 | grep -q "only for this test" || die "a password is in the log of the NAS"
ok "the copy is encrypted"

# --- Whoever has taken over the server cannot delete or change the copies ---

http() {
  curl --silent --path-as-is --user "minipc:$(<"$work/login")" --output /dev/null --write-out '%{http_code}' \
    "$@"
}
base="http://127.0.0.1:$port/minipc"
before="$(on_nas 'cd /nas/copies && find . -type f ! -path "*/locks/*" -exec sha256sum {} + | sort')"
for file in $(on_nas 'cd /nas/copies/minipc && ls -d config keys/* snapshots/* index/* && ls data/*/* | sed "s|data/../|data/|"'); do
  [[ "$(http -X DELETE "$base/$file")" == 403 ]] || die "$file could be deleted"
  [[ "$(http --data-binary forged "$base/$file")" == 403 ]] || die "$file could be replaced"
  [[ "$(http -X PUT --data-binary forged "$base/$file")" == 405 ]] || die "$file could be replaced"
done
[[ "$(http -X DELETE "$base/")" == 405 && "$(http -X DELETE "http://127.0.0.1:$port/")" == 401 ]] ||
  die "the whole copy could be deleted"
[[ "$(http "http://127.0.0.1:$port/other/config")" == 401 ]] || die "other directories are open"
[[ "$(curl -s -o /dev/null -w '%{http_code}' "$base/config")" == 401 ]] || die "no password needed"
copies forget --keep-last 1 --prune >/dev/null 2>&1 || true
copies forget latest --prune >/dev/null 2>&1 || true
[[ "$(on_nas 'cd /nas/copies && find . -type f ! -path "*/locks/*" -exec sha256sum {} + | sort')" == "$before" ]] ||
  die "the copies have changed"
copies check || die "the copies are damaged"
ok "deleting and overwriting are refused: $(wc -l <<<"$before") files tried"

# --- Interruptions ---

real_restic="$(command -v restic)"
cat > "$work/bin/restic" <<SHIM
#!/usr/bin/env bash
[[ " \$* " != *" backup "* ]] || set -- --limit-upload 3000 "\$@"
# In the foreground: otherwise it leaves the process group, and a signal to the group misses restic.
exec timeout --foreground "\${RESTIC_TIMEOUT:-600}" "$real_restic" "\$@"
SHIM
chmod +x "$work/bin/restic"
number_of_packs() { on_nas 'find /nas/copies/minipc/data -type f | wc -l'; }
interrupted_run() { # <name of the new document> <seconds after which restic gives up>
  head -c 60000000 /dev/urandom > "$work/documents/media/$1.pdf"
  packs="$(number_of_packs)"
  # In an own process group, so that a signal reaches everything, like one from systemd.
  PATH="$work/bin:$PATH" RESTIC_TIMEOUT="$2" setsid "$backup" > "$work/log" 2>&1 &
  run=$!
  for _ in $(seq 150); do [[ "$(number_of_packs)" -lt $((packs + 1)) ]] || break; sleep 0.2; done
  [[ "$(number_of_packs)" -gt "$packs" ]] || die "the copy did not start: $(cat "$work/log")"
}
copied="$(status copy)"
sleep 1
interrupted_run large 40
docker rm -f "$nas" >/dev/null
wait "$run" || die "a lost connection is not an error: $(cat "$work/log")"
grep -q "connection to the NAS was lost" "$work/log" || die "$(cat "$work/log")"
[[ "$(status copy)" == "$copied" && "$(status last_error)" == null ]] || die "$("$backup" status)"
start_nas
nas_ready
[[ "$(number_of_copies)" == 1 ]] || die "an interrupted copy looks complete"
ok "NAS switched off during the copy"

sleep 1
interrupted_run larger 600
kill -TERM -- "-$run"
! wait "$run" || die "a stopped run looks successful"
# restic still cleans up and holds the lock until then. systemd waits for it as well.
flock --timeout 60 "$STATE_DIRECTORY/lock" true || die "restic did not stop"
[[ "$(status last_error)" == stopped* && ! -e "$work/backups/.partial" ]] || die "$("$backup" status)"
"$backup" copy >/dev/null
[[ "$(status last_error)" == null ]] || die "$("$backup" status)"
[[ "$(number_of_copies)" == 2 ]] || die "$(number_of_copies) copies instead of 2"
copies restore latest --target "$work/restored2" >/dev/null
diff -r "$(newest "$work/backups")" "$work/restored2" || die "the copy differs"
rm -r "$work/restored2" "$work"/documents/media/large*.pdf
ok "stopped run leaves nothing behind, the next one completes the copy"

# A check locks the copy for everybody else. After a power cut the lock stays.
RESTIC_REST_USERNAME=minipc RESTIC_REST_PASSWORD="only for this test" restic --quiet --no-cache --repo "$target" \
  --password-file "$work/password" --limit-download 100 check --read-data >/dev/null 2>&1 &
check=$!
number_of_locks() { on_nas 'find /nas/copies/minipc/locks -type f | wc -l'; }
for _ in $(seq 100); do [[ "$(number_of_locks)" -eq 0 ]] || break; sleep 0.2; done
must_fail "another computer is working on the copy" "$backup" copy
kill -KILL "$check"
wait "$check" 2>/dev/null || true
[[ "$(number_of_locks)" -gt 0 ]] || die "no lock left to test with"
"$backup" copy >/dev/null
[[ "$(number_of_locks)" -eq 0 ]] || die "the old lock is still there"
ok "a lock of an active check is respected, one that was left behind is removed"

# --- Mistakes ---

echo "something else" > "$work/password"
must_fail "wrong password" "$backup" copy
[[ "$(status last_error)" == "wrong password for the copies" ]] || die "$("$backup" status)"
echo "only for this test" > "$work/password"
echo "something else" > "$work/login"
must_fail "refuses the user name or password" "$backup" copy
echo "only for this test" > "$work/login"
"$backup" copy >/dev/null
[[ "$(status last_error)" == null ]] || die "$("$backup" status)"
ok "wrong passwords are errors at once"

start_nas --max-size=1000
nas_ready
echo new > "$work/documents/media/new.pdf"
sleep 1
"$backup" local >/dev/null
if PATH="$work/bin:$PATH" RESTIC_TIMEOUT=10 "$backup" copy > "$work/log" 2>&1; then die "a full NAS is not noticed"; fi
grep -q "the NAS is full" "$work/log" || die "$(cat "$work/log")"
start_nas
nas_ready
"$backup" copy >/dev/null
ok "a full NAS is an error"

mkdir -p "$small"
set_config BACKUP_DIR "$small"
"$backup" local >/dev/null
kept="$(newest "$small")"
set_config MIN_FREE_MB 99999999
must_fail "not enough space" "$backup" local
set_config MIN_FREE_MB 1
# The disk fills up while the backup is running.
cat > "$work/bin/docker" <<SHIM
#!/usr/bin/env bash
[[ " \$* " != *" pg_dump "* ]] || dd if=/dev/zero of="$small/filler" bs=1M 2>/dev/null || true
exec "$(command -v docker)" "\$@"
SHIM
chmod +x "$work/bin/docker"
sleep 1
if PATH="$work/bin:$PATH" "$backup" local > "$work/log" 2>&1; then die "a full disk is not noticed"; fi
rm "$small/filler" "$work/bin/docker"
grep -q "cannot dump" "$work/log" || die "$(cat "$work/log")"
[[ "$(newest "$small")" == "$kept" && "$(count "$small")" == 1 && ! -e "$small/.partial" ]] ||
  die "a failed backup left something behind: $(ls -A "$small")"
set_config BACKUP_DIR "$work/backups"
ok "a full disk is an error and leaves the older backups alone"

set_config MOUNT_POINT "$work/backups"
must_fail "the data is locked" "$backup"
set_config MOUNT_POINT ""
ok "nothing runs while the data is locked"

# --- Restore test ---

latest="$(newest "$work/backups")"
cp -a "$latest" "$work/original"
echo "documents public.lost|1|1" >> "$latest/ROWS"
(cd "$latest" && sha256sum -- *.* FILE_COUNT ROWS > SHA256SUMS)
set_config COPY_REPOSITORY ""
must_fail "the restored rows differ" "$backup" restore-test
echo x >> "$latest/jobs.dump"
must_fail "checksums do not match" "$backup" restore-test
set_config COPY_REPOSITORY "$target"
rm -r "$latest"
mv "$work/original" "$latest"
"$backup" restore-test
echo "not the same" > "$latest/$media/one.pdf"
must_fail "a file in the copy differs" "$backup" restore-test
echo changed > "$latest/$media/one.pdf"
ok "the restore test compares contents"

rm -rf "$STATE_DIRECTORY/cache"
# shellcheck disable=SC2016 # runs in the container
on_nas 'cp -a /nas/copies /nas/good; cd /nas/copies/minipc/data
  for f in */*; do printf "\377\376\375" | dd of="$f" bs=1 seek=40 conv=notrunc 2>/dev/null; done'
tested="$(status restore_test)"
if "$backup" restore-test > "$work/log" 2>&1; then die "a damaged copy passed the restore test"; fi
grep -q "homelab-backup: restore test: .*copy" "$work/log" || die "$(cat "$work/log")"
[[ "$(status restore_test)" == "$tested" && "$(status last_error)" == "restore test:"* ]] || die "$("$backup" status)"
on_nas 'rm -r /nas/copies/minipc/data/*/*'
# Noticed while copying or by the check, depending on what restic has in its cache
if "$backup" copy > "$work/log" 2>&1; then die "missing data is not noticed"; fi
grep -Eq "homelab-backup: the (check of the )?copy failed" "$work/log" || die "$(cat "$work/log")"
on_nas 'rm -r /nas/copies/minipc'
must_fail "have disappeared" "$backup" copy
"$backup" init
"$backup" copy >/dev/null
[[ "$(number_of_copies)" == 1 ]] || die "no new copy"
on_nas 'rm -r /nas/copies && mv /nas/good /nas/copies'
rm -rf "$STATE_DIRECTORY/cache"
"$backup" copy >/dev/null
ok "damaged, missing and replaced copies are noticed"

# --- Attached disk ---

must_fail "not a repository" "$backup" copy "$work/disk"
target="$work/disk"
copies init
copies backup --host minipc --tag daily --time "2020-01-01 00:00:00" "$first"
"$backup" copy "$work/disk" >/dev/null
"$backup" copy "$work/disk" >/dev/null
[[ "$(number_of_copies)" == 2 ]] || die "the copy of 2020 should be gone, the recent ones should stay"
target="rest:http://127.0.0.1:$port/minipc/"
ok "copy to an attached disk"

# --- Old and failed local backups ---

copies_before="$(number_of_copies)" local_before="$(count "$work/backups")"
touch -d '20 days ago' "$first" "$second"
mv "$work/documents" "$work/moved"
must_fail "does not exist" "$backup"
[[ "$(count "$work/backups")" == "$local_before" ]] || die "a failed backup changed the others"
mv "$work/moved" "$work/documents"
sleep 1
"$backup" >/dev/null
[[ ! -d "$first" && ! -d "$second" && "$(count "$work/backups")" == $((local_before - 1)) ]] ||
  die "old backups were not deleted"
[[ "$(number_of_copies)" == $((copies_before + 1)) ]] || die "copies were deleted together with local backups"
ok "old local backups are deleted, their copies stay"

# --- Everything is gone except the NAS and the two passwords (docs/runbooks/restore.md) ---

expected="$(newest "$work/backups")"
cp "$expected/ROWS" "$work/rows"
mkdir "$work/before"
cp -a "$work/stacks" "$work/documents" "$work/before/"
docker rm -f -v "$container" >/dev/null
rm -rf "$work/backups" "$work/state" "$work/stacks" "$work/documents"

copies restore latest --target "$work/restore" >/dev/null
cd "$work/restore"
sha256sum --check --quiet SHA256SUMS
rsync --archive "files$work/stacks/" "$work/stacks/"
rsync --archive "files$work/documents/" "$work/documents/"
for dir in stacks documents; do
  diff -r "$work/before/$dir" "$work/$dir" || die "$dir differ after the restore"
done
start_database "$empty"
echo "new" | docker exec -i "$empty" create-app-database later >/dev/null
gunzip --stdout globals.sql.gz | grep -E '^ALTER ROLE' |
  docker exec -i "$empty" psql -q -v ON_ERROR_STOP=1 -U postgres -d postgres
for dump in *.dump; do
  docker exec -i "$empty" pg_restore --clean --if-exists --exit-on-error -U postgres -d "${dump%.dump}" < "$dump"
done
docker exec -e PGPASSWORD=test4 "$empty" psql -q -h "$(docker exec "$empty" hostname)" -U later -d later \
  -c 'SELECT 1' >/dev/null || die "the old password of the application does not work"
set_config PG_CONTAINER "$empty"
mkdir -p "$work/backups"
"$backup"
diff "$work/rows" "$(newest "$work/backups")/ROWS" || die "rows differ after the restore"
ok "complete restore into an empty system, and the next backup continues the old copies"
