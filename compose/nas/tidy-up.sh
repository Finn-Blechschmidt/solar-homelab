#!/bin/sh
# Once a year: allows an administrator's computer to delete old backups (docs/runbooks/nas-setup.md).
# Run it by hand as root in the Task Scheduler of DSM. It starts a second server that may delete, on
# port 8001 and with its own password, and stops it after three hours. The access rules of the tailnet
# let only administrators reach this port, never the mini PC.
set -eu

user="${1:-homelab}"
server="$(cd "$(dirname "$0")" && pwd)"
folder="$(dirname "$server")"
duration="${DURATION:-10800}"
listen=127.0.0.1:8001 # DSM 6: ":8001", see start.sh
PATH="$PATH:/usr/local/bin"

[ "$(id -u)" = 0 ] || { echo "tidy-up: choose the user root for this task"; exit 1; }
[ -s "${server}/htpasswd-tidy-up" ] || { echo "tidy-up: the file htpasswd-tidy-up is missing"; exit 1; }
ids="$(id -u "$user"):$(id -g "$user")"
chown "$ids" "${server}/htpasswd-tidy-up"
chmod 400 "${server}/htpasswd-tidy-up"

close() {
  docker stop homelab-tidy-up >/dev/null 2>&1 || true
  [ -z "${pid:-}" ] || kill "$pid" 2>/dev/null || true
  rm -f "${server}/htpasswd-tidy-up"
  echo "tidy-up: closed"
}
trap close EXIT
trap 'exit 1' TERM INT HUP

echo "tidy-up: port 8001 is open for $((duration / 60)) minutes"
if [ -d "${PACKAGES:-/var/packages}/ContainerManager" ]; then
  image="$(sed -n 's/^ *image: //p' "${server}/docker-compose.yml")"
  docker run --detach --rm --name homelab-tidy-up --user "$ids" --read-only --cap-drop ALL \
    --security-opt no-new-privileges:true --publish "${listen}:8000" \
    --volume "${folder}/copies:/data" --volume "${server}/htpasswd-tidy-up:/server/htpasswd:ro" \
    "$image" rest-server --path=/data --htpasswd-file=/server/htpasswd --private-repos >/dev/null
else
  su -s /bin/sh "$user" -c "exec '${server}/rest-server' --listen=${listen} --path='${folder}/copies' \
    --htpasswd-file='${server}/htpasswd-tidy-up' --private-repos" &
  pid=$!
fi
sleep "$duration" &
wait $!
