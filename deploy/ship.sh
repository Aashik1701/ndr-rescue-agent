#!/bin/bash
# Build here and send the image to the server. No registry and no source on the server.
#   deploy/ship.sh root@SERVER            build, send, release
#   deploy/ship.sh root@SERVER --prepare  build and send only (before `rescue init`)
set -euo pipefail
cd "$(dirname "$0")/.."
host=${1:?Give the server, for example root@203.0.113.10}
remote() { if [ -n "${REMOTE:-}" ]; then $REMOTE "$@"; else ssh "$host" "$@"; fi; }
tag=${TAG:-$(date -u +%Y%m%d-%H%M)-$(git rev-parse --short HEAD)$([ -z "$(git status --porcelain -uno)" ] || echo -edited)}
docker build --platform "${PLATFORM:-linux/amd64}" -t "rescue-app:$tag" .
remote mkdir -p /opt/rescue/deploy
COPYFILE_DISABLE=1 tar --no-xattrs -czf - docker-compose.yml deploy | remote tar -xzf - -C /opt/rescue --no-same-owner
docker save "rescue-app:$tag" | gzip -1 | remote docker load
if [ "${2:-}" = --prepare ]; then
  remote sh -s <<< "[ -s /opt/rescue/.release ] || echo $tag > /opt/rescue/.release"
  echo "Sent $tag"
else
  remote /opt/rescue/deploy/rescue release "$tag"
fi
