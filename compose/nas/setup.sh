#!/bin/sh
# Prepares a Synology NAS for the backups (docs/runbooks/nas-setup.md). Run it as root in the Task
# Scheduler of DSM, after the files are in <shared folder>/server. Repeating it does no harm.
set -eu

user="${1:-homelab}"
server="$(cd "$(dirname "$0")" && pwd)"
copies="$(dirname "$server")/copies"
version=0.15.0

say() { echo "setup: $*"; }
fail() {
  say "FAILED: $*"
  exit 1
}

[ "$(id -u)" = 0 ] || fail "choose the user root for this task"
uid="$(id -u "$user" 2>/dev/null)" || fail "create the user ${user} in DSM first"
gid="$(id -g "$user")"
[ "$uid" != 0 ] || fail "${user} must not be an administrator account"

# The line may come from an editor on Windows.
[ -s "${server}/htpasswd" ] || fail "the file htpasswd is missing in ${server}"
tr -d '\r' < "${server}/htpasswd" > "${server}/htpasswd.new"
mv "${server}/htpasswd.new" "${server}/htpasswd"
# shellcheck disable=SC2016 # a literal $2y$
grep -Eq '^[A-Za-z0-9._-]+:\$2[aby]\$' "${server}/htpasswd" || fail "htpasswd has no line like minipc:\$2y\$..."

mkdir -p "$copies"
chown -R "${uid}:${gid}" "$copies"
chmod 700 "$copies"
chown "${uid}:${gid}" "${server}/htpasswd"
chmod 400 "${server}/htpasswd"

if [ -d "${PACKAGES:-/var/packages}/ContainerManager" ]; then
  sed -i "s/^\( *user: \)\"[0-9:]*\"/\1\"${uid}:${gid}\"/" "${server}/docker-compose.yml"
  grep -q "user: \"${uid}:${gid}\"" "${server}/docker-compose.yml" || fail "cannot enter the user in docker-compose.yml"
  say "OK. Next: create the project in Container Manager"
else
  case "$(uname -m)" in
    x86_64) arch=amd64 sum=822e3d7211077305ec358a8c6548ef46307ae53f71bc6a4a6da72ac53e35e007 ;;
    aarch64) arch=arm64 sum=1ed250ee1cc6229ca0d22085616292233d9714d4820bf5e4c37e1b29fc4de8ea ;;
    armv7l) arch=armv7 sum=df98f24ee92952f0a3cc84ce3e0f1e37548d6480e0d7c92557279f2461d607d5 ;;
    i686) arch=386 sum=d796d4252c71bf71f82e64c264ec7d2c93a88fcae6d1bba1e07e97e39e3a2665 ;;
    *) fail "there is no program for this processor: $(uname -m)" ;;
  esac
  name="rest-server_${version}_linux_${arch}"
  archive="${server}/${name}.tar.gz"
  url="https://github.com/restic/rest-server/releases/download/v${version}/${name}.tar.gz"
  # Can also be downloaded on a computer and put into the folder by hand.
  [ -s "$archive" ] || curl -fsSL -o "$archive" "$url" || fail "cannot download ${url}, put the file into ${server} yourself"
  if ! echo "${sum}  ${archive}" | sha256sum -c - >/dev/null 2>&1; then
    rm -f "$archive"
    fail "the checksum of ${name}.tar.gz is wrong, the file was deleted"
  fi
  tar -xzf "$archive" -C "$server"
  mv "${server}/${name}/rest-server" "${server}/rest-server"
  rm -r "${server:?}/${name}" "$archive"
  chown 0:0 "${server}/rest-server"
  chmod 755 "${server}/rest-server" "${server}/start.sh"
  "${server}/rest-server" --version >/dev/null 2>&1 || fail "the program does not run on this system"
  say "OK. Next: create the task that runs ${server}/start.sh as ${user} at every start"
fi
df -h "$copies"
