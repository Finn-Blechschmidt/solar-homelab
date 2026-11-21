#!/usr/bin/env bash
# Send a Wake-on-LAN magic packet to the GPU server.
# Configuration: /etc/homelab/wol.env (WOL_MAC, WOL_BROADCAST).
set -euo pipefail

CONFIG="${WOL_CONFIG:-/etc/homelab/wol.env}"
# shellcheck source=/dev/null
source "$CONFIG"

if [[ -z "${WOL_MAC:-}" ]]; then
  echo "wake-gpu-server: WOL_MAC is not configured in $CONFIG" >&2
  exit 1
fi

args=()
if [[ -n "${WOL_BROADCAST:-}" ]]; then
  args+=(-i "$WOL_BROADCAST")
fi

exec wakeonlan "${args[@]}" "$WOL_MAC"
