#!/usr/bin/env bash
# Backup of this host (docs/adr/0016-backup-to-a-nas-at-a-second-place.md).
#
#   homelab-backup                       the daily run: local backup, copy to the NAS, checks
#   homelab-backup local                 only the local backup
#   homelab-backup copy                  copy the newest local backup to the NAS and check the copy
#   homelab-backup copy /mnt/disk/repo   the same to an attached disk
#   homelab-backup restore-test          restore the newest copy into a throw-away database
#   homelab-backup init                  set up an empty copy after the NAS was replaced
#   homelab-backup status
#
# The NAS runs in append-only mode: nothing in here can delete or change a copy on it.
# Configuration: /etc/homelab/postgres-backup.env
set -euo pipefail
umask 077

CONFIG="${BACKUP_CONFIG:-/etc/homelab/postgres-backup.env}"
# shellcheck source=/dev/null
source "$CONFIG"
STATE="${STATE_DIRECTORY:-/var/lib/homelab-backup}"
STATUS="${STATE}/status.json"
PARTIAL="${BACKUP_DIR}/.partial"
SCRATCH="${BACKUP_DIR}/.restore-test"
TEST_CONTAINER="${RESTORE_CONTAINER:-homelab-restore-test}"

repository="$COPY_REPOSITORY"
previous=""    # the local backup before this one
health=""      # address that says whether the NAS is on; empty for a disk
errors=""      # file with the messages of the last restic command
problem=""     # reason of a failure for the status file, never contents or file names
nas_off_code=1 # exit code if the NAS is off
tracked=true   # false: a copy that does not belong into the status file

say() { echo "homelab-backup: $*"; }
fail() {
  problem="$*"
  say "$*" >&2
  exit 1
}

# --- Status file, read by homelab-status -------------------------------------

get_status() { jq --raw-output --arg key "$1" '.[$key] // empty' "$STATUS" 2>/dev/null || true; }

set_status() {
  local old
  old="$(jq --compact-output 'objects' "$STATUS" 2>/dev/null)" || old=""
  [[ -n "$old" ]] || old='{}'
  jq --null-input --argjson old "$old" --arg key "$1" --arg value "$2" \
    '{local: null, copy: null, copy_checked: null, restore_test: null, last_error: null} + $old
     + {($key): (if $value == "" then null else $value end)}' > "${STATUS}.new"
  chmod 0644 "${STATUS}.new"
  mv "${STATUS}.new" "$STATUS"
}

now() { date --iso-8601=seconds; }
time_of() { date --iso-8601=seconds --reference="$1"; }

finish() {
  local code=$?
  set +e
  rm -rf "$PARTIAL" "$SCRATCH"
  rm -f "$errors"
  docker rm --force --volumes "$TEST_CONTAINER" >/dev/null 2>&1
  if [[ "$tracked" == true ]]; then
    [[ $code -eq 0 ]] || set_status last_error "${problem:-stopped, see journalctl -u homelab-backup}"
    [[ $code -ne 0 ]] || set_status last_error ""
  fi
  exit "$code"
}

# --- Local backup ------------------------------------------------------------

newest_backup() { find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '20*' | sort | tail -n 1; }

need_space() {
  local needed=$(($1 / 1048576)) free
  free="$(df --output=avail --block-size=1M "$BACKUP_DIR" | tail -n 1)"
  [[ $((free - needed)) -ge "$MIN_FREE_MB" ]] ||
    fail "not enough space: ${needed} MB needed, $((free)) MB free, ${MIN_FREE_MB} MB must stay free"
}

pg() { docker exec -i "$PG_CONTAINER" "$@"; }

# One line per table: number of rows and a checksum of their contents, independent of the order.
# Tables without data in the backup count as empty, so a restored database must give the same lines.
fingerprint_sql() {
  cat <<'SQL'
SET timezone = 'UTC'; SET datestyle = 'ISO'; SET intervalstyle = 'postgres';
SET bytea_output = 'hex'; SET extra_float_digits = 1;
SELECT format(
  CASE WHEN c.relname = ANY (string_to_array(:'without_data', ' ')) THEN 'SELECT %L, 0, 0' ELSE
    'SELECT %L, count(*), coalesce(sum((''x'' || left(md5(backup_row::text), 15))::bit(60)::bigint), 0)
     FROM ONLY %s AS backup_row' END,
  current_database() || ' ' || n.nspname || '.' || c.relname, c.oid::regclass)
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind = 'r' AND c.relpersistence <> 't' AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND NOT EXISTS (SELECT FROM pg_depend d
    WHERE d.classid = 'pg_class'::regclass AND d.objid = c.oid AND d.deptype = 'e')
ORDER BY n.nspname COLLATE "C", c.relname COLLATE "C" \gexec
SQL
}

# The dump and the fingerprint see the same state, although the applications keep writing.
dump_database() {
  local db="$1" table without_data="" from to session snapshot=""
  local -a options=()
  for table in "${EXCLUDED_TABLES[@]}"; do
    [[ "${table%%.*}" == "$db" ]] || continue
    options+=("--exclude-table-data=*.${table#*.}")
    without_data+="${without_data:+ }${table#*.}"
  done
  coproc SESSION {
    pg psql --no-psqlrc -qAt -v ON_ERROR_STOP=1 -v without_data="$without_data" -U "$PG_USER" -d "$db"
  }
  session="$SESSION_PID"
  exec {from}<&"${SESSION[0]}" {to}>&"${SESSION[1]}"
  echo "SET idle_in_transaction_session_timeout = 0;
    BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY; SELECT pg_export_snapshot();" >&"$to"
  read -r snapshot <&"$from" || fail "no connection to the database ${db}"

  # Not compressed, so that restic finds the unchanged parts of yesterday's dump. It compresses itself.
  pg pg_dump -U "$PG_USER" --format=custom --compress=0 --snapshot="$snapshot" "${options[@]}" "$db" \
    </dev/null > "${PARTIAL}/${db}.dump" || fail "cannot dump the database ${db}"
  # A dump that pg_restore cannot list is not a backup.
  pg pg_restore --list < "${PARTIAL}/${db}.dump" >/dev/null || fail "the dump of ${db} is not readable"

  { fingerprint_sql && echo '\q'; } >&"$to"
  cat <&"$from" >> "${PARTIAL}/ROWS"
  exec {from}<&- {to}>&-
  wait "$session" || fail "cannot read the tables of ${db}"
}

# Unchanged files are hard links to the previous backup and take no extra space.
copy_files() {
  local dir="$1" code=0
  shift
  rsync --archive ${previous:+"--link-dest=${previous}/files${dir}"} "$@" "${dir}/" "${PARTIAL}/files${dir}/" ||
    code=$?
  # 24: a file was deleted while the copy was running, e.g. a temporary one.
  [[ $code -eq 0 || $code -eq 24 ]]
}

local_backup() {
  local stamp db dir needed list
  local -a databases
  previous="$(newest_backup)"
  stamp="$(date +%Y-%m-%d_%H%M%S)"

  # An interrupted run never looks like a finished backup.
  rm -rf "$PARTIAL"
  mkdir -p "${PARTIAL}/files"

  # After a start of the host the database may need a moment.
  for _ in $(seq "${DATABASE_WAIT_SECONDS:-120}"); do
    ! pg pg_isready -q -h 127.0.0.1 -U "$PG_USER" </dev/null >/dev/null 2>&1 || break
    sleep 1
  done
  list="$(pg psql -U "$PG_USER" -d postgres -At </dev/null \
    -c "SELECT datname FROM pg_database WHERE NOT datistemplate AND datname <> 'postgres' ORDER BY 1")" ||
    fail "the database server does not answer"
  [[ -n "$list" ]] || fail "no database found in container ${PG_CONTAINER}"
  mapfile -t databases <<<"$list"

  needed="$(pg psql -U "$PG_USER" -d postgres -At </dev/null \
    -c "SELECT sum(pg_database_size(oid))::bigint FROM pg_database WHERE NOT datistemplate")"
  for dir in "${FILE_DIRS[@]}"; do
    [[ -d "$dir" ]] || fail "directory ${dir} does not exist"
    mkdir -p "${PARTIAL}/files${dir}"
    needed=$((needed + $(copy_files "$dir" --dry-run --stats --no-human-readable |
      awk '/^Total transferred file size/ { print $5 }')))
  done
  need_space "$needed"

  pg pg_dumpall -U "$PG_USER" --globals-only </dev/null | gzip > "${PARTIAL}/globals.sql.gz"
  for db in "${databases[@]}"; do
    dump_database "$db"
  done
  # Files after the databases: a document added in between is then only unknown to
  # the database, instead of missing on disk.
  for dir in "${FILE_DIRS[@]}"; do
    copy_files "$dir"
  done
  if [[ -n "$LUKS_DEVICE" ]]; then
    cryptsetup luksHeaderBackup "$LUKS_DEVICE" --header-backup-file "${PARTIAL}/luks-header.img"
    cryptsetup isLuks "${PARTIAL}/luks-header.img" || fail "the copy of the LUKS header is not usable"
    if [[ -n "$previous" ]] && cmp --silent "${previous}/luks-header.img" "${PARTIAL}/luks-header.img"; then
      ln --force "${previous}/luks-header.img" "${PARTIAL}/luks-header.img"
    fi
  fi

  (
    cd "$PARTIAL"
    find files -type f -printf x | wc -c > FILE_COUNT
    sha256sum -- *.* FILE_COUNT ROWS > SHA256SUMS
  )
  sync --file-system "$PARTIAL"
  mv "$PARTIAL" "${BACKUP_DIR}/${stamp}"
  set_status local "$(time_of "${BACKUP_DIR}/${stamp}")"

  find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '20*' -mtime "+${KEEP_DAYS}" -exec rm -rf {} +
  say "${#databases[@]} database(s) and ${#FILE_DIRS[@]} directories saved as ${stamp}"
}

# --- Copy --------------------------------------------------------------------

use_repository() {
  local pattern='^rest:(https?://[A-Za-z0-9.-]+(:[0-9]+)?)/[A-Za-z0-9._-]+/$'
  [[ -s "$COPY_PASSWORD_FILE" ]] || fail "no password for the copies"
  if [[ "$repository" =~ $pattern ]]; then
    health="${BASH_REMATCH[1]}/healthz"
    [[ -s "$COPY_LOGIN_FILE" ]] || fail "no password for the NAS"
  elif [[ "$repository" != /* ]]; then
    fail "the target must be /path or rest:http://host:port/name/ (the password belongs in a file)"
  elif [[ ! -f "${repository}/config" ]]; then
    fail "${repository} is not a repository. Is the disk mounted?"
  fi
}

# The passwords are in the environment of restic only, never in its arguments.
run_restic() {
  local login=""
  [[ -z "$health" ]] || login="$(<"$COPY_LOGIN_FILE")"
  RESTIC_REST_USERNAME="$COPY_USER" RESTIC_REST_PASSWORD="$login" RESTIC_PASSWORD_FILE="$COPY_PASSWORD_FILE" \
    RESTIC_CACHE_DIR="${STATE}/cache" restic --repo "$repository" --quiet "$@" 2> "$errors"
}

nas_answers() { curl --silent --fail --noproxy '*' --max-time 10 --output /dev/null "$health"; }

nas_off() {
  say "$*"
  problem="$*"
  exit "$nas_off_code"
}

wait_for_nas() {
  local end=$((SECONDS + COPY_WAIT_SECONDS))
  until nas_answers; do
    [[ $SECONDS -lt $end ]] || nas_off "the NAS did not answer, the next run tries again"
    sleep "${COPY_POLL_SECONDS:-30}"
  done
}

# After a failed restic command: say why, in words that help.
explain() {
  cat "$errors" >&2
  if [[ -n "$health" ]]; then
    nas_answers || nas_off "the connection to the NAS was lost, the next run continues"
    ! grep -q '(401)' "$errors" || fail "the NAS refuses the user name or password"
    ! grep -q '(507)' "$errors" || fail "the NAS is full or its size limit is reached"
  fi
  ! grep -q 'already locked' "$errors" || fail "another computer is working on the copy"
  fail "$*"
}

open_repository() {
  local code=0
  # Without a lock: one that was left behind by a power cut would stop it here, before "unlock".
  run_restic cat config --no-lock >/dev/null || code=$?
  case "$code" in
    0) ;;
    10)
      # Only the very first time. Later, an empty NAS means that all copies are gone.
      [[ -z "$(get_status copy)" ]] || fail "the copies on the NAS have disappeared"
      run_restic init || explain "cannot set up the copy"
      ;;
    12) fail "wrong password for the copies" ;;
    *) explain "cannot open the copy" ;;
  esac
  # Removes only locks of runs that ended without cleaning up, never the lock of an active one.
  run_restic unlock || explain "cannot remove old locks"
}

copy() {
  local newest
  newest="$(newest_backup)"
  [[ -n "$newest" ]] || fail "no backup in ${BACKUP_DIR}"
  open_repository
  # Started inside the directory, so that the copy begins with its contents and not with the date.
  # A new hard link changes the ctime of a file; size, mtime and inode show whether it is the same.
  (cd "$newest" && run_restic backup --host "$COPY_NAME" --tag daily --group-by host --ignore-ctime .) ||
    explain "the copy failed"
  say "${newest##*/} copied to ${repository}"

  if [[ -n "$health" ]]; then
    set_status copy "$(time_of "$newest")"
    run_restic check --with-cache || explain "the check of the copy failed"
    set_status copy_checked "$(now)"
  else
    # Counts from the newest copy, so old ones stay if this host stops making new ones.
    run_restic forget --host "$COPY_NAME" --tag daily --group-by host --keep-within "${DISK_KEEP_DAYS}d" --prune ||
      explain "cannot delete old copies"
    run_restic check --read-data-subset 10% || explain "the copy is damaged"
  fi
}

# --- Restore test ------------------------------------------------------------

restore_test_due() {
  local last
  last="$(get_status restore_test)"
  [[ -z "$last" || $(($(date +%s) - $(date --date="$last" +%s))) -ge $((RESTORE_TEST_DAYS * 86400)) ]]
}

test_pg() { docker exec -i "$TEST_CONTAINER" "$@"; }

# Loads every dump in the current directory into a PostgreSQL without network and compares all rows
# with the state at the time of the backup. The running database is not touched.
test_databases() {
  local image dump db
  image="$(docker inspect --format '{{.Config.Image}}' "$PG_CONTAINER")"
  docker rm --force --volumes "$TEST_CONTAINER" >/dev/null 2>&1 || true
  docker run --detach --name "$TEST_CONTAINER" --network none --memory 1g \
    --env POSTGRES_USER="$PG_USER" --env POSTGRES_HOST_AUTH_METHOD=trust "$image" >/dev/null
  # -h: the temporary server of the init phase listens on the socket only.
  for _ in $(seq 120); do
    ! test_pg pg_isready -q -h 127.0.0.1 -U "$PG_USER" </dev/null || break
    sleep 1
  done
  test_pg pg_isready -q -h 127.0.0.1 -U "$PG_USER" </dev/null || fail "restore test: the server did not start"

  # The superuser exists already, every other role comes from the backup.
  gunzip --stdout globals.sql.gz | grep -vxF "CREATE ROLE ${PG_USER};" |
    test_pg psql -q -v ON_ERROR_STOP=1 -U "$PG_USER" -d postgres >/dev/null || fail "restore test: cannot restore the roles"
  for dump in *.dump; do
    db="${dump%.dump}"
    test_pg createdb -U "$PG_USER" "$db" </dev/null
    test_pg pg_restore --exit-on-error -U "$PG_USER" -d "$db" < "$dump" || fail "restore test: cannot restore ${db}"
    fingerprint_sql |
      test_pg psql --no-psqlrc -qAt -v ON_ERROR_STOP=1 -v without_data="" -U "$PG_USER" -d "$db" >> "${SCRATCH}/rows"
  done
  cmp --silent ROWS "${SCRATCH}/rows" || fail "restore test: the restored rows differ from the backup"
  docker rm --force --volumes "$TEST_CONTAINER" >/dev/null
}

restore_test() {
  local source snapshots id path files file read_back=0
  source="$(newest_backup)"
  [[ -n "$source" ]] || fail "no backup in ${BACKUP_DIR}"
  need_space "$((3 * $(cat "$source"/*.dump | wc -c)))"
  rm -rf "$SCRATCH"
  mkdir "$SCRATCH"

  if [[ -n "$health" ]]; then
    snapshots="$(run_restic snapshots --json --host "$COPY_NAME" --tag daily)" || explain "cannot list the copies"
    read -r id path < <(jq --raw-output 'max_by(.time) | "\(.id) \(.paths[0])"' <<<"$snapshots")
    [[ "$id" != null ]] || fail "restore test: there is no copy yet"
    source="${BACKUP_DIR}/${path##*/}"
    [[ -d "$source" ]] || fail "restore test: the newest copy is older than all local backups"
    run_restic restore "$id" --target "${SCRATCH}/copy" --exclude /files >/dev/null ||
      explain "restore test: the copy cannot be read"
    cd "${SCRATCH}/copy"
  else
    cd "$source"
  fi
  sha256sum --check --quiet SHA256SUMS || fail "restore test: checksums do not match"
  test_databases

  if [[ -n "$health" ]]; then
    files="$(run_restic ls --json "$id" |
      jq --raw-output 'select(.type == "file" and (.path | startswith("/files/"))) | 1' | wc -l)" ||
      explain "restore test: the copy cannot be read"
    while IFS= read -r -d '' file <&3; do
      # The message does not name the file, because the log is not on the encrypted disk.
      run_restic dump "$id" "/${file}" | cmp --silent - "${source}/${file}" ||
        explain "restore test: a file in the copy differs"
      read_back=$((read_back + 1))
    done 3< <(cd "$source" && find files -type f -print0 | shuf --zero-terminated --head-count="$RESTORE_TEST_FILES")
    # Another twelfth every month, so that everything is read once a year.
    run_restic check --read-data-subset "$((10#$(date +%m)))/12" || explain "the copy is damaged"
  else
    files="$(find files -type f -printf x | wc -c)"
  fi
  [[ "$files" == "$(<FILE_COUNT)" ]] || fail "restore test: ${files} files instead of $(<FILE_COUNT)"
  set_status restore_test "$(now)"
  say "${source##*/} can be restored: $(wc -l < ROWS) tables compared, ${files} files, ${read_back} of them read back"
}

# --- Commands ----------------------------------------------------------------

daily_run() {
  nas_off_code=0
  local_backup
  if [[ -n "$repository" ]]; then
    use_repository
    wait_for_nas
    copy
  fi
  ! restore_test_due || restore_test
}

command="${1:-run}"
if [[ "$command" == status ]]; then
  cat "$STATUS"
  exit 0
fi
[[ -z "$MOUNT_POINT" ]] || mountpoint --quiet "$MOUNT_POINT" || {
  say "the data is locked" >&2
  exit 1
}
install -d -m 0755 "$STATE"
exec 9>> "${STATE}/lock"
flock --nonblock 9 || {
  say "another run is active" >&2
  exit 1
}
errors="$(mktemp)"
trap finish EXIT
trap 'exit 143' TERM INT HUP

case "$command" in
  run) daily_run ;;
  local) local_backup ;;
  copy)
    if [[ $# -gt 1 ]]; then
      tracked=false
      repository="$2"
    fi
    use_repository
    [[ -z "$health" ]] || nas_answers || nas_off "the NAS does not answer"
    copy
    ;;
  restore-test)
    [[ -z "$repository" ]] || use_repository
    [[ -z "$health" ]] || nas_answers || nas_off "the NAS does not answer"
    restore_test
    ;;
  init)
    use_repository
    run_restic init || explain "cannot set up the copy"
    set_status copy ""
    ;;
  *) fail "usage: homelab-backup [local | copy [/path] | restore-test | init | status]" ;;
esac
