#!/bin/bash
# Replace one operator's sign-in token on the server. The old one stops working.
#   deploy/new-token.sh root@SERVER judge
# Add a role to change it at the same time: viewer, agent or lead.
#   deploy/new-token.sh root@SERVER judge lead
# The new token is never shown. It is saved on the server in operators.txt.
set -euo pipefail
host=${1:?Give the server, for example root@203.0.113.10} name=${2:?Give the operator, for example judge}
[[ $name =~ ^[a-z0-9][a-z0-9_-]*$ ]] || { echo "Unknown operator" >&2; exit 2; }
to=${3:-}
[[ $to =~ ^(viewer|agent|lead)?$ ]] || { echo "The role is viewer, agent or lead" >&2; exit 2; }
[ "$name" != monitor ] || { echo "The monitor's token is also in monitor.env. Change it by hand." >&2; exit 2; }
remote() { if [ -n "${REMOTE:-}" ]; then $REMOTE "$@"; else ssh "$host" "$@"; fi; }
remote bash -s "$name" "$to" << 'SERVER'
main() {
  set -euo pipefail
  umask 077
  cd /opt/rescue
  local name=$1 entry token digest role
  entry="(OPS_OPERATORS=|,)$name:([a-z]+):[0-9a-f]{64}"
  if [ "$(grep -E '^OPS_OPERATORS=' .env | grep -oE "$entry" | wc -l)" != 1 ]; then
    echo "Expected one entry for $name. Nothing was changed." >&2
    exit 1
  fi
  role=$(grep -E '^OPS_OPERATORS=' .env | grep -oE "$entry" | cut -d: -f2)
  role=${2:-$role}
  token=$(openssl rand -hex 32)
  digest=$(printf %s "$token" | sha256sum | cut -d' ' -f1)
  cp -p .env .env.before
  sed -E "/^OPS_OPERATORS=/s/$entry/\\1$name:$role:$digest/" .env.before > .env
  if ! deploy/rescue restart < /dev/null; then
    cat .env.before > .env
    rm .env.before
    deploy/rescue restart < /dev/null || true
    echo "The app did not start. The old token was put back." >&2
    exit 1
  fi
  rm .env.before
  { grep -v "^$name (" operators.txt 2> /dev/null || true; echo "$name ($role): $token"; } > .operators.new
  mv .operators.new operators.txt
  echo "New token for $name saved in /opt/rescue/operators.txt. The old one no longer works."
}
main "$@"
SERVER
