#!/usr/bin/env bash
# The encrypted data of this host (docs/adr/0013-encryption-at-rest.md, 0015-data-opens-itself.md).
#
#   homelab-data init     set up an empty partition, once
#   homelab-data enroll   make the automatic key match the configuration (asks for the password)
#   homelab-data unlock   ask for the password, end an emergency lock, start everything
#   homelab-data lock     emergency lock: stop everything, close the data, stay closed after a restart
#   homelab-data status
#
# Used by the units only: start, web, lock-now, lock-failed
# Configuration: /etc/homelab/data.env, serve.conf and end-sessions.conf
set -euo pipefail
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
cd /

CONFIG="${DATA_CONFIG:-/etc/homelab/data.env}"
# shellcheck source=/dev/null
source "$CONFIG"

: "${DEVICE:?}" "${MOUNT:?}" "${UNLOCK:?}"
MAPPER=homelab-data
RUN=/run/homelab-data
KEYFILE=/etc/homelab/data.key
FLAG=/var/lib/homelab-data/locked # on the system disk, so that it survives a restart
SERVICES=(docker.socket docker.service containerd.service)

say() { echo "homelab-data: $*"; }
fail() {
  say "$*" >&2
  exit 1
}

set_state() {
  echo "$1" > "${RUN}/state.new"
  mv "${RUN}/state.new" "${RUN}/state"
}
state() { cat "${RUN}/state" 2>/dev/null || echo unknown; }

is_open() { [[ -e "/dev/mapper/${MAPPER}" ]]; }
is_luks() { cryptsetup isLuks "$DEVICE" 2>/dev/null; }
dm_name() { basename "$(readlink -f "/dev/mapper/${MAPPER}")"; }
is_suspended() { is_open && [[ "$(cat "/sys/block/$(dm_name)/dm/suspended" 2>/dev/null)" == 1 ]]; }

emergency() { [[ -e "$FLAG" ]]; }
start_emergency() {
  mkdir -p "${FLAG%/*}"
  date --iso-8601=seconds > "$FLAG"
  sync "$FLAG" "${FLAG%/*}"
}

# Run a command, but never wait longer than some seconds, not even for a process that cannot be killed.
bounded() {
  local seconds="$1" pid
  shift
  "$@" &
  pid=$!
  for ((i = 0; i < seconds * 5; i++)); do
    if ! kill -0 "$pid" 2>/dev/null; then
      wait "$pid"
      return
    fi
    sleep 0.2
  done
  kill -KILL "$pid" 2>/dev/null
  say "gave up after ${seconds} s: $*" >&2
  return 124
}

check_swap() {
  local device type
  while read -r device _; do
    type="$(lsblk --noheadings --nodeps --output TYPE "$device" 2>/dev/null || echo file)"
    [[ "$device" == /dev/zram* || "$type" == crypt ]] ||
      fail "unencrypted swap ${device} could contain parts of the data; remove it first"
  done < <(tail -n +2 /proc/swaps)
}

# --- Keys -----------------------------------------------------------------------------------------

has_tpm_key() { cryptsetup luksDump --dump-json-metadata "$DEVICE" | grep -q '"systemd-tpm2"'; }
keyfile_works() {
  [[ -s "$KEYFILE" ]] &&
    cryptsetup open --test-passphrase --disable-external-tokens --key-file "$KEYFILE" "$DEVICE" 2>/dev/null
}
remove_keyfile() {
  [[ -e "$KEYFILE" ]] || return 0
  ! keyfile_works || cryptsetup luksRemoveKey --batch-mode "$DEVICE" "$KEYFILE"
  shred --remove "$KEYFILE"
}

# The password always stays valid. There is no other fallback: if the configured key is missing or does not
# work, the data stays closed and the unit fails.
open_automatically() { # further options for cryptsetup
  case "$UNLOCK" in
    tpm)
      has_tpm_key || fail "there is no key for the TPM yet, run: homelab-data enroll"
      cryptsetup open "$@" --token-only --token-type systemd-tpm2 "$DEVICE" "$MAPPER"
      ;;
    keyfile)
      [[ -s "$KEYFILE" ]] || fail "${KEYFILE} is missing, run: homelab-data enroll"
      cryptsetup open "$@" --disable-external-tokens --key-file "$KEYFILE" "$DEVICE" "$MAPPER"
      ;;
    *) return 1 ;;
  esac
}
# Without --disable-external-tokens, cryptsetup would use the TPM and never ask.
open_with_password() { cryptsetup open "$@" --disable-external-tokens "$DEVICE" "$MAPPER"; }

enroll() {
  [[ -t 0 ]] || fail "enroll needs a terminal"
  is_luks || fail "${DEVICE} is not set up, run: homelab-data init"
  case "$UNLOCK" in
    tpm)
      [[ -e /dev/tpmrm0 ]] || fail "no TPM 2.0 found. Switch it on in the BIOS, or set encrypted_data_unlock: keyfile"
      if ! has_tpm_key || ! open_automatically --test-passphrase 2>/dev/null; then
        # A key for another chip has to go first, otherwise systemd-cryptenroll keeps it and does nothing.
        ! has_tpm_key || systemd-cryptenroll --wipe-slot=tpm2 "$DEVICE"
        say "the data password is needed once"
        # Not bound to the state of the firmware: the system disk is not encrypted, so that would only lock
        # out the owner after an update.
        systemd-cryptenroll --tpm2-device=auto --tpm2-pcrs= "$DEVICE"
      fi
      remove_keyfile
      ;;
    keyfile)
      if ! keyfile_works; then
        rm -f "$KEYFILE"
        (umask 377 && head -c 64 /dev/urandom > "$KEYFILE")
        say "the data password is needed once"
        # The key is random, so it needs no slow derivation.
        cryptsetup luksAddKey --disable-external-tokens --pbkdf pbkdf2 --pbkdf-force-iterations 1000 \
          "$DEVICE" "$KEYFILE"
      fi
      ! has_tpm_key || systemd-cryptenroll --wipe-slot=tpm2 "$DEVICE"
      ;;
    password)
      ! has_tpm_key || systemd-cryptenroll --wipe-slot=tpm2 "$DEVICE"
      remove_keyfile
      say "no automatic key: somebody has to type the password after every restart"
      return 0
      ;;
  esac
  open_automatically --test-passphrase || fail "the automatic key does not work"
  say "the data now opens by itself after a start (${UNLOCK}). The password stays valid"
}

make_directories() {
  install -d -m 0755 "$MOUNT"
  install -d -m 0711 "${MOUNT}/docker" "${MOUNT}/containerd"
  install -d -m 0700 "${MOUNT}/backups" "${MOUNT}/secrets"
  install -d -m 0750 "${MOUNT}/stacks"
  install -d -m 0755 "${MOUNT}/documents"
}

init() {
  [[ -t 0 ]] || fail "init needs a terminal"
  [[ -b "$DEVICE" ]] || fail "${DEVICE} does not exist"
  [[ "$(lsblk --noheadings --output NAME "$DEVICE" | wc -l)" -eq 1 ]] || fail "${DEVICE} is in use"
  # Never overwrite anything that looks like data.
  [[ -z "$(wipefs --noheadings "$DEVICE")" ]] || fail "${DEVICE} is not empty: $(wipefs "$DEVICE")"
  check_swap

  say "choose a password of at least six random words and store it in two places"
  cryptsetup luksFormat --type luks2 --verify-passphrase "$DEVICE"
  enroll
  say "opening the data"
  if [[ "$UNLOCK" == password ]]; then open_with_password; else open_automatically; fi
  mkfs.ext4 -q -L "$MAPPER" "/dev/mapper/${MAPPER}"
  mkdir -p "$MOUNT"
  # Nothing can be written to the unencrypted disk by mistake while the data is locked.
  mountpoint --quiet "$MOUNT" || chattr +i "$MOUNT"
  mount -o noatime "/dev/mapper/${MAPPER}" "$MOUNT"
  make_directories
  start_everything
}

# --- Web access -----------------------------------------------------------------------------------

# Make tailscale serve match the state: the server page always, everything else only while the data is open.
# The settings survive a restart of the host, therefore everything is removed first.
web() {
  local kind port when target
  command -v tailscale >/dev/null || return 0
  bounded 10 tailscale serve reset || return 1
  while read -r kind port when target; do
    [[ "$kind" =~ ^(https|tcp)$ ]] || continue
    [[ "$when" == always || "$(state)" == unlocked ]] || continue
    # </dev/null: it asks questions if the tailnet has no HTTPS certificates.
    bounded 20 tailscale serve --bg "--${kind}=${port}" "$target" </dev/null >/dev/null || return 1
  done < /etc/homelab/serve.conf
}

# --- Start ----------------------------------------------------------------------------------------

psql_run() { docker exec postgres psql -v ON_ERROR_STOP=1 -U postgres -At "$@"; }

wait_until_healthy() {
  say "waiting for ${1}, up to two minutes"
  for _ in $(seq 120); do
    [[ "$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{end}}' "$1")" == starting ]] ||
      return 0
    sleep 1
  done
  say "warning: ${1} is not ready yet" >&2
}

# After a lock or a restart nobody stays signed in.
end_sessions() {
  local kind first rest found
  if ! docker container inspect postgres >/dev/null 2>&1; then
    say "no database yet"
    return 0
  fi
  for _ in $(seq 120); do
    ! docker exec postgres pg_isready -q -h 127.0.0.1 || break
    sleep 1
  done
  # File descriptor 3: docker exec would swallow the rest of the list from standard input.
  # Applications that are not installed are skipped. Everything else has to work: if an update moves
  # the sessions to another table, this must fail loudly.
  while read -r kind first rest <&3; do
    case "$kind" in
      sql)
        found="$(psql_run -d postgres -c "SELECT 1 FROM pg_database WHERE datname = '${first}'")" || return 1
        [[ -n "$found" ]] || continue
        found="$(psql_run -d "$first" -c "SELECT 1 FROM pg_tables WHERE schemaname = 'public' LIMIT 1")" || return 1
        [[ -n "$found" ]] || continue
        psql_run -q -d "$first" -c "$rest" || return 1
        ;;
      exec | restart)
        [[ -n "$(docker ps --quiet --filter "name=^${first}$")" ]] || continue
        if [[ "$kind" == exec ]]; then
          docker exec "$first" sh -c "$rest" >/dev/null || return 1
        else
          docker restart "$first" >/dev/null || return 1
          wait_until_healthy "$first"
        fi
        ;;
      *) continue ;;
    esac
    say "ended the sessions in ${first}"
  done 3< /etc/homelab/end-sessions.conf
}

# homelab-data.service, at every start of the host and after an unlock.
start() {
  if emergency; then
    set_state locked
    say "emergency lock since $(<"$FLAG"): only \"homelab-data unlock\" with the password opens the data"
    return 0
  fi
  if ! is_open; then
    if [[ "$UNLOCK" == password ]] || { [[ -b "$DEVICE" ]] && ! is_luks; }; then
      set_state locked
      say "waiting for \"homelab-data unlock\" (the first time: init)"
      return 0
    fi
  fi
  # Until the state is "unlocked", homelab-guard lets nobody through to an application. This also holds if
  # tailscale serve still has its old settings and cannot be changed yet, e.g. without internet.
  set_state starting
  trap 'set_state start-failed; refresh_status' EXIT
  web || say "warning: tailscale serve cannot be changed yet" >&2
  check_swap
  is_open || open_automatically || fail "the data could not be opened automatically"
  mountpoint --quiet "$MOUNT" || mount -o noatime "/dev/mapper/${MAPPER}" "$MOUNT"
  systemctl start containerd.service docker.service
  end_sessions || fail "could not end the old sessions, the web access stays off"
  trap - EXIT
  ! emergency || fail "locked in the meantime"
  # The web access comes last, when nobody is signed in any more.
  set_state unlocked
  systemctl restart --no-block homelab-web.service
  refresh_status
  say "unlocked"
}

# The long part runs as a service: it survives a lost connection, and a lock can stop it.
start_everything() {
  exec 9>&-
  say "starting everything, this can take some minutes"
  systemctl reset-failed homelab-data.service 2>/dev/null || true
  systemctl restart homelab-data.service || {
    journalctl --unit homelab-data.service --lines 15 --output cat --no-pager >&2
    fail "the start failed"
  }
  status
}

unlock() {
  check_swap
  is_luks || fail "${DEVICE} is not set up, run: homelab-data init"
  [[ ! -e "/dev/mapper/${MAPPER}-dead" ]] ||
    fail "a process still holds the data from before the lock. Restart the host (systemctl reboot), then unlock"
  if is_suspended; then
    cryptsetup luksResume --disable-external-tokens "$MAPPER"
  elif ! is_open; then
    open_with_password
  elif emergency; then
    open_with_password --test-passphrase # a lock that failed: the data is still open
  fi
  rm -f "$FLAG"
  start_everything
}

refresh_status() { systemctl start --no-block homelab-status.service 2>/dev/null || true; }

# --- Lock -----------------------------------------------------------------------------------------

close_data() {
  while mountpoint --quiet "$MOUNT"; do
    bounded 10 umount --recursive "$MOUNT" || return 1
  done
  ! is_open || bounded 15 cryptsetup close "$MAPPER" || return 1
  ! is_open
}

kill_containers() {
  bounded 10 systemctl kill --signal=SIGKILL docker.service containerd.service 'docker-*.scope'
  pkill -KILL containerd-shim
} 2>/dev/null

# Processes that still use the data
users_of_data() {
  local name
  name="$(dm_name)"
  {
    # -M: only if it is a mount point. Without it, fuser lists everything that uses the file system on
    # which the empty directory lies, i.e. the whole system.
    fuser -M -m "$MOUNT"
    fuser "/dev/${name}"
    # Copies of the mount that a service keeps in its own view of the file systems
    mountpoint --quiet "$MOUNT" ||
      grep -lE "^[0-9]+ [0-9]+ $(<"/sys/block/${name}/dev") " /proc/[0-9]*/mountinfo | cut -d / -f 3
  } 2>/dev/null | grep -oE '[0-9]+' | sort -un
}

kill_users() {
  local pid name
  for pid in $(users_of_data); do
    name="$(cat "/proc/${pid}/comm" 2>/dev/null)"
    # Never the way in, never this script
    [[ "$pid" -gt 1 && "$pid" != "$$" && "$name" != sshd* ]] || continue
    say "stopping ${name} (${pid}), it uses the data"
    kill -KILL "$pid"
  done
}

# The last way to close the data while something still holds on to it. Whatever that is gets errors from now on.
tear_off() {
  local dead="${MAPPER}-dead"
  bounded 10 sync
  bounded 15 cryptsetup luksSuspend "$MAPPER"
  # Only suspended, everything that touches the device would wait forever, even a restart of the host. So
  # replace it with one that answers every access with an error, and get it out of the way of the next unlock.
  bounded 10 umount --lazy "$MOUNT"
  bounded 15 dmsetup wipe_table --force --noflush "$MAPPER" &&
    bounded 5 dmsetup rename "$MAPPER" "$dead" &&
    bounded 5 dmsetup remove --deferred "$dead" # as soon as nobody holds it any more
}

# homelab-lock.service. Every step runs even if an earlier one failed, and none can block the rest: all of it
# has to end before TimeoutStartSec of the unit.
lock_now() {
  set +e
  local group
  start_emergency # first of all: from now on a restart does not open the data either
  set_state locking
  bounded 10 systemctl stop homelab-data.service homelab-web.service
  systemctl reset-failed homelab-data.service homelab-web.service 2>/dev/null
  # An unlock in a terminal may still be waiting for the password.
  if ! flock --nonblock 9; then
    group="$(<"${RUN}/group")"
    [[ ! "$group" =~ ^[0-9]+$ || "$group" -le 1 ]] || kill -KILL -- "-${group}"
    flock --timeout 5 9
  fi
  start_emergency
  set_state locking
  web || say "warning: tailscale serve could not be changed" >&2

  bounded 10 systemctl stop 'pg-*.service' 'homelab-backup*.service' 'homelab-restore*.service'
  bounded 40 systemctl stop "${SERVICES[@]}"
  kill_containers
  local deadline=$((SECONDS + 45))
  until close_data; do
    [[ $SECONDS -lt $deadline ]] || break
    say "data still in use"
    kill_containers
    kill_users
    sleep 1
  done

  if is_open; then
    say "cannot close the data, removing the key from the memory" >&2
    tear_off
    if is_open && ! is_suspended; then
      say "that failed, too: switching off" >&2
      set_state poweroff
      bounded 15 systemctl poweroff --force
      sleep 10
      echo o > /proc/sysrq-trigger
      exit 1
    fi
  fi
  echo 3 > /proc/sys/vm/drop_caches &
  set_state locked
  refresh_status
  say "locked"
}

lock() {
  start_emergency
  systemctl start homelab-lock.service || fail "THE LOCK FAILED. See: journalctl -u homelab-lock"
  status
}

status() {
  say "state: $(state)"
  ! emergency || say "emergency lock since $(<"$FLAG")"
  ! is_suspended || say "the key was removed from the memory. Do not restart the host now, that would hang: unlock first"
  is_luks || return 0
  say "automatic key: ${UNLOCK}$(
    case "$UNLOCK" in
      tpm) has_tpm_key || echo " (missing, run: homelab-data enroll)" ;;
      keyfile) keyfile_works || echo " (missing, run: homelab-data enroll)" ;;
      *) echo " (none)" ;;
    esac
  )"
  ! mountpoint --quiet "$MOUNT" || df --human-readable "$MOUNT"
}

[[ $EUID -eq 0 ]] || fail "run it as root"
[[ "$UNLOCK" =~ ^(password|tpm|keyfile)$ ]] || fail "unknown value for encrypted_data_unlock: ${UNLOCK}"
mkdir -p "$RUN"
exec 9<> "${RUN}/lock"

case "${1:-}" in
  init | enroll | unlock)
    flock --nonblock 9 || fail "another run is active"
    ps -o pgid= $$ | tr -d ' ' > "${RUN}/group"
    "$1"
    ;;
  start | web | lock | status) "$1" ;;
  lock-now) lock_now ;;
  # OnFailure of homelab-lock.service
  lock-failed)
    ! is_open || is_suspended || set_state lock-failed
    refresh_status
    ;;
  *) fail "usage: homelab-data init|enroll|unlock|lock|status" ;;
esac
