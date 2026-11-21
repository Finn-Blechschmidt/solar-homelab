#!/usr/bin/env bash
# Send a message through the dedicated infrastructure Telegram bot.
# Usage: notify-telegram "message text"
# Configuration: /etc/homelab/alerting.env (TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID).
# Without a token and chat ID the script logs and exits successfully, so
# unconfigured hosts do not fail their timers.
set -euo pipefail

CONFIG="${ALERTING_CONFIG:-/etc/homelab/alerting.env}"
# shellcheck source=/dev/null
source "$CONFIG"

message="${1:?usage: notify-telegram \"message\"}"

if [[ -z "${TELEGRAM_BOT_TOKEN:-}" || -z "${TELEGRAM_CHAT_ID:-}" ]]; then
  echo "notify-telegram: not configured, message not sent: $message" >&2
  exit 0
fi

# The bot token goes through stdin (curl --config) so it never appears in the
# process list.
curl --silent --show-error --fail --max-time 20 --config - \
  --data-urlencode "chat_id=${TELEGRAM_CHAT_ID}" \
  --data-urlencode "text=[$(hostname)] ${message}" \
  >/dev/null <<EOF
url = "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage"
EOF
