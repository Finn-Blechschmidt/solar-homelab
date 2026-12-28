#!/usr/bin/env bash
# Copy the newest backup, encrypted with restic, to another machine or disk.
#
#   pg-backup-sync                  to COPY_REPOSITORY; started every hour by a timer
#   pg-backup-sync /mnt/disk/repo   to an attached disk
#
# The other side never gets the password. A target that is off is normal; it is
# reported once a day if the last copy is older than COPY_ALERT_DAYS.
set -euo pipefail

CONFIG="${BACKUP_CONFIG:-/etc/homelab/postgres-backup.env}"
# shellcheck source=/dev/null
source "$CONFIG"
STATE="${STATE_DIRECTORY:-/var/lib/homelab-backup}"
export RESTIC_PASSWORD_FILE="$COPY_PASSWORD_FILE" RESTIC_CACHE_DIR="${STATE}/cache" RESTIC_PROGRESS_FPS=0

repository="${1:-${COPY_REPOSITORY:-}}"
if [[ ! "$repository" =~ ^(sftp:[A-Za-z0-9@._-]+:)?/[A-Za-z0-9._/-]+$ ]]; then
  echo "pg-backup-sync: the target must be /path or sftp:user@host:/path" >&2
  exit 1
fi
[[ -s "$RESTIC_PASSWORD_FILE" ]] || { echo "pg-backup-sync: no password for the copies" >&2; exit 1; }

oldest="$(find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '20*' | sort | head -n 1)"
newest="$(find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '20*' | sort | tail -n 1)"
if [[ -z "$newest" ]]; then
  echo "pg-backup-sync: no backup in ${BACKUP_DIR}" >&2
  exit 1
fi

run_restic() {
  restic --repo "$repository" --quiet \
    -o sftp.args="-o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=30" "$@"
}

copy() {
  local code=0
  run_restic cat config >/dev/null 2>"${STATE}/error" || code=$?
  if [[ $code -eq 10 && "$repository" == sftp:* ]]; then
    run_restic init || return 1
  elif [[ $code -ne 0 ]]; then
    # 12: wrong password. Waiting does not help, so this is an error at once.
    [[ $code -ne 12 ]] || { cat "${STATE}/error" >&2; exit 1; }
    return 1
  fi
  # The date is part of the path, so restic compares contents: nothing is stored twice.
  run_restic backup --host "$COPY_NAME" --tag nightly "$newest" || return 1
  # Counts from the newest copy, so old copies stay if this host stops making new ones.
  run_restic forget --host "$COPY_NAME" --tag nightly --group-by host \
    --keep-within "$((COPY_KEEP_DAYS))d" --prune || return 1
  # Read back a part of the data once a month.
  if [[ -z "$(find "$STATE" -maxdepth 1 -name checked -mtime -30)" ]]; then
    run_restic check --read-data-subset=10% || { echo "pg-backup-sync: the copy is damaged" >&2; exit 1; }
    touch "${STATE}/checked"
  fi
}

mkdir -p "$STATE"
if [[ $# -gt 0 ]]; then
  [[ "$repository" == sftp:* || -f "${repository}/config" ]] || {
    echo "pg-backup-sync: ${repository} is not a repository. Is the disk mounted?" >&2
    exit 1
  }
  rm -f "${STATE}/checked"
  copy || { cat "${STATE}/error" >&2; exit 1; }
  echo "pg-backup-sync: ${newest##*/} copied to ${repository}"
  exit 0
fi

if [[ -f "${STATE}/synced" && "$(<"${STATE}/synced")" == "${newest##*/}" ]]; then
  exit 0
fi
if copy; then
  echo "${newest##*/}" > "${STATE}/synced"
  echo "pg-backup-sync: ${newest##*/} copied"
  exit 0
fi

reference="$oldest"
[[ ! -f "${STATE}/synced" ]] || reference="${STATE}/synced"
overdue="$(find "$reference" -maxdepth 0 -mtime "+${COPY_ALERT_DAYS}")"
reported="$(find "$STATE" -maxdepth 1 -name reported -mmin -1440)"
if [[ -n "$overdue" && -z "$reported" ]]; then
  touch "${STATE}/reported"
  echo "pg-backup-sync: no copy for more than ${COPY_ALERT_DAYS} days" >&2
  exit 1
fi
echo "pg-backup-sync: target not reachable, trying again later"
