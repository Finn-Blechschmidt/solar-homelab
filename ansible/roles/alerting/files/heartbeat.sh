#!/usr/bin/env bash
# Host heartbeat: run basic health checks and ping Healthchecks.io.
# A missing ping makes Healthchecks.io alert, which also catches the case where
# the whole host or site is down. A failing check pings the /fail endpoint.
set -euo pipefail

CONFIG="${ALERTING_CONFIG:-/etc/homelab/alerting.env}"
# shellcheck source=/dev/null
source "$CONFIG"

problems=()

usage="$(df --output=pcent / | tail -n 1 | tr -dc '0-9')"
if [[ "$usage" -ge "${DISK_USAGE_LIMIT_PERCENT:-90}" ]]; then
  problems+=("root filesystem ${usage}% full")
fi

if command -v docker >/dev/null 2>&1 && ! systemctl is-active --quiet docker; then
  problems+=("docker service is not running")
fi

url="${HEALTHCHECKS_HEARTBEAT_URL:-}"

if [[ ${#problems[@]} -gt 0 ]]; then
  summary="$(IFS='; '; echo "${problems[*]}")"
  echo "heartbeat: $summary" >&2
  if [[ -n "$url" ]]; then
    curl --silent --max-time 20 --retry 2 --data-raw "$summary" "${url%/}/fail" >/dev/null || true
  fi
  exit 1
fi

if [[ -n "$url" ]]; then
  curl --silent --show-error --fail --max-time 20 --retry 2 "$url" >/dev/null
fi
