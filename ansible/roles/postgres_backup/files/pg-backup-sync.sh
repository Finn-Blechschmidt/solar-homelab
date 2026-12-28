#!/usr/bin/env bash
# Copy the backups to SYNC_TARGET (user@host:/path) over SSH. The target is only
# on for a part of the day, so a timer tries every hour. An unreachable target is
# normal; it is reported once a day if the copy is older than SYNC_ALERT_DAYS.
set -euo pipefail

CONFIG="${BACKUP_CONFIG:-/etc/homelab/postgres-backup.env}"
# shellcheck source=/dev/null
source "$CONFIG"
STATE="${STATE_DIRECTORY:-/var/lib/homelab-backup}"

if [[ ! "${SYNC_TARGET:-}" =~ ^[A-Za-z0-9@._-]+:/[A-Za-z0-9._/-]+$ ]]; then
  echo "pg-backup-sync: SYNC_TARGET is not configured as user@host:/path" >&2
  exit 1
fi

backups=()
while IFS= read -r backup; do
  backups+=("$backup")
done < <(find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name '20*' | sort)
if [[ ${#backups[@]} -eq 0 ]]; then
  echo "pg-backup-sync: no backup in ${BACKUP_DIR}" >&2
  exit 1
fi
newest="$(basename "${backups[-1]}")"

if [[ -f "${STATE}/synced" && "$(<"${STATE}/synced")" == "$newest" ]]; then
  exit 0
fi

ssh_options=(-o BatchMode=yes -o ConnectTimeout=10)

copy() {
  # Without --delete: after a rebuild of this host its nearly empty backup
  # directory must not erase the good copies.
  rsync --archive --hard-links --exclude=/.partial --rsh="ssh ${ssh_options[*]}" \
    "${BACKUP_DIR}/" "${SYNC_TARGET}/" || return 1
  # shellcheck disable=SC2029  # expanded here on purpose, both values are checked
  ssh "${ssh_options[@]}" "${SYNC_TARGET%%:*}" \
    "find '${SYNC_TARGET#*:}' -mindepth 1 -maxdepth 1 -type d -name '20*' -mtime '+$((SYNC_KEEP_DAYS))' -exec rm -rf {} +"
}

if copy; then
  echo "$newest" > "${STATE}/synced"
  echo "pg-backup-sync: copied up to ${newest}"
  exit 0
fi

reference="${backups[0]}"
[[ ! -f "${STATE}/synced" ]] || reference="${STATE}/synced"
overdue="$(find "$reference" -maxdepth 0 -mtime "+${SYNC_ALERT_DAYS}")"
reported="$(find "$STATE" -maxdepth 1 -name reported -mmin -1440)"
if [[ -n "$overdue" && -z "$reported" ]]; then
  touch "${STATE}/reported"
  echo "pg-backup-sync: no copy for more than ${SYNC_ALERT_DAYS} days" >&2
  exit 1
fi
echo "pg-backup-sync: target not reachable, trying again later"
