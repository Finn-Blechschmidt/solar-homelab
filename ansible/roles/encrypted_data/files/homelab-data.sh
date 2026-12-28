#!/usr/bin/env bash
# The encrypted data of this host (docs/adr/0013-encryption-at-rest.md).
#
#   homelab-data init     set up an empty partition, once
#   homelab-data unlock   ask for the password, start everything
#   homelab-data lock     stop everything and close the data, switch off if that fails
#   homelab-data status
#
# Configuration: /etc/homelab/data.env, serve.conf and end-sessions.conf
set -euo pipefail

CONFIG="${DATA_CONFIG:-/etc/homelab/data.env}"
# shellcheck source=/dev/null
source "$CONFIG"

: "${DEVICE:?}" "${MOUNT:?}"
MAPPER=homelab-data
RUN=/run/homelab-data
REQUEST=/run/homelab-guard/lock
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

is_open() { [[ -e "/dev/mapper/${MAPPER}" ]]; }

check_swap() {
  local device type
  while read -r device _; do
    type="$(lsblk --noheadings --nodeps --output TYPE "$device" 2>/dev/null || echo file)"
    [[ "$device" == /dev/zram* || "$type" == crypt ]] ||
      fail "unencrypted swap ${device} could contain parts of the data; remove it first"
  done < <(tail -n +2 /proc/swaps)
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
  say "once more, to open it"
  cryptsetup open "$DEVICE" "$MAPPER"
  mkfs.ext4 -q -L "$MAPPER" "/dev/mapper/${MAPPER}"
  mkdir -p "$MOUNT"
  # Nothing can be written to the unencrypted disk by mistake while the data is locked.
  chattr +i "$MOUNT"
  mount -o noatime "/dev/mapper/${MAPPER}" "$MOUNT"
  make_directories
  start_all
}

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
  for _ in $(seq 60); do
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

# Web access for the tailnet. It is off while the data is locked.
serve() {
  local kind port target
  command -v tailscale >/dev/null || return 0
  while read -r kind port target; do
    [[ "$kind" =~ ^(https|tcp)$ ]] || continue
    tailscale serve --bg "--${kind}=${port}" "$target" >/dev/null || return 1
  done < /etc/homelab/serve.conf
}

start_all() {
  # The web access comes last, when nobody is signed in any more.
  ! command -v tailscale >/dev/null || tailscale serve reset || true
  systemctl start containerd.service docker.service
  end_sessions || fail "could not end the old sessions, the web access stays off"
  serve || say "warning: tailscale serve failed, the web access is off" >&2
  set_state unlocked
  say "unlocked"
}

unlock() {
  check_swap
  if ! is_open; then
    cryptsetup isLuks "$DEVICE" || fail "${DEVICE} is not set up, run: homelab-data init"
    cryptsetup open "$DEVICE" "$MAPPER"
  fi
  mountpoint --quiet "$MOUNT" || mount -o noatime "/dev/mapper/${MAPPER}" "$MOUNT"
  start_all
}

close_data() {
  mountpoint --quiet "$MOUNT" && { umount --recursive "$MOUNT" || return 1; }
  ! is_open || cryptsetup close "$MAPPER"
}

# Every step runs even if an earlier one failed.
lock() {
  set +e
  if ! is_open; then
    set_state locked
    say "locked already"
    return 0
  fi
  set_state locking
  timeout 5 tailscale serve reset
  systemctl stop 'pg-*.service'
  timeout 40 systemctl stop "${SERVICES[@]}" ||
    systemctl kill --signal=SIGKILL "${SERVICES[@]}"
  local try
  for try in 1 2 3 4 5 6; do
    close_data && break
    say "data still in use, attempt ${try}"
    pkill -KILL containerd-shim
    fuser --kill --mount "$MOUNT" >/dev/null 2>&1
    sleep 2
  done
  if is_open; then
    say "cannot close the data, switching off" >&2
    set_state poweroff
    sync
    sleep "${POWEROFF_DELAY:-15}" # time for the message
    systemctl poweroff --force
    exit 1
  fi
  sync
  echo 3 > /proc/sys/vm/drop_caches
  set_state locked
  say "locked"
}

[[ $EUID -eq 0 ]] || fail "run it as root"
mkdir -p "$RUN"
exec 9<> "${RUN}/pid"

case "${1:-}" in
  init | unlock)
    flock --nonblock 9 || fail "another run is active"
    echo $$ > "${RUN}/pid"
    "$1"
    ;;
  lock)
    # A lock never waits for an unlock that is still running.
    if ! flock --nonblock 9; then
      kill "$(<"${RUN}/pid")" 2>/dev/null || true
      flock --timeout 5 9 || true
    fi
    rm -f "$REQUEST"
    lock
    ;;
  status)
    if is_open && mountpoint --quiet "$MOUNT"; then
      say "unlocked"
      df --human-readable "$MOUNT"
    else
      say "locked"
    fi
    ;;
  *) fail "usage: homelab-data init|unlock|lock|status" ;;
esac
