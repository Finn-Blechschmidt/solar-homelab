#!/usr/bin/env bash
# Copy the backup directory to SYNC_TARGET (user@host:/path) over SSH.
# Intended to run after the GPU server has woken up in the morning; it is
# triggered by the job system, not by a timer (the target is off at night).
set -euo pipefail

CONFIG="${BACKUP_CONFIG:-/etc/homelab/postgres-backup.env}"
# shellcheck source=/dev/null
source "$CONFIG"

if [[ -z "${SYNC_TARGET:-}" ]]; then
  echo "pg-backup-sync: SYNC_TARGET is not configured" >&2
  exit 1
fi

exec rsync --archive --delete --rsh="ssh -o BatchMode=yes" \
  "${BACKUP_DIR}/" "${SYNC_TARGET}/"
