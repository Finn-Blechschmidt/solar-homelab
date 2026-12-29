#!/bin/sh
# Store for the encrypted backups on a Synology NAS without Container Manager, the same as
# docker-compose.yml. Started by the Task Scheduler of DSM at every start, as the user "homelab".
set -u

cd "$(dirname "$0")" || exit 1
if [ "$(id -u)" = 0 ]; then
  echo "start: choose the user homelab for this task, not root"
  exit 1
fi

# Tailscale on DSM 7 hands connections over on this address, so the home network cannot reach the port.
# With DSM 6, or if the mini PC gets no connection: ":8000".
listen=127.0.0.1:8000

if curl -fsS -o /dev/null "http://127.0.0.1:${listen##*:}/healthz" 2>/dev/null; then
  echo "start: runs already"
  exit 0
fi
while :; do
  # --max-size: bytes, about 80 % of the free space
  ./rest-server --listen="$listen" --path=../copies --htpasswd-file=./htpasswd \
    --append-only --private-repos --max-size=500000000000
  echo "start: ended with code $?, starting again in 30 seconds"
  sleep 30
done
