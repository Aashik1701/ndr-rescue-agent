#!/bin/bash
# Let GitHub release to a server that is already running. Run once, on your computer.
#   deploy/autodeploy.sh root@SERVER          allow it, and create the key if needed
#   deploy/autodeploy.sh root@SERVER --off    remove the key's access
# If you do not log in as root:
#   REMOTE="ssh -i KEY.pem ubuntu@SERVER sudo" deploy/autodeploy.sh ubuntu@SERVER
set -euo pipefail
cd "$(dirname "$0")/.."
host=${1:?Give the server, for example root@203.0.113.10}
key=${DEPLOY_KEY:-$HOME/.ssh/rescue_deploy}
remote() { if [ -n "${REMOTE:-}" ]; then $REMOTE "$@"; else ssh "$host" "$@"; fi; }

if [ "${2:-}" = --off ]; then
  remote rm -f /etc/sudoers.d/rescue-deploy /home/rescue-deploy/.ssh/authorized_keys
  echo "GitHub can no longer release to this server"
  exit
fi
[ -f "$key" ] || ssh-keygen -q -t ed25519 -N '' -C rescue-deploy -f "$key"
public=$(cut -d' ' -f1,2 "$key.pub")
remote test -s /opt/rescue/.release || { echo "No release found in /opt/rescue on the server" >&2; exit 1; }
COPYFILE_DISABLE=1 tar --no-xattrs -czf - deploy/receive | remote tar -xzf - -C /opt/rescue --no-same-owner
remote bash -s <<SETUP
set -euo pipefail
chown root:root /opt/rescue/deploy/receive
chmod 755 /opt/rescue/deploy/receive
id rescue-deploy > /dev/null 2>&1 || useradd --create-home --shell /bin/sh rescue-deploy
# No password can match this. The key is the only way in.
usermod -p '*' rescue-deploy
# Root owns the key file, so the deploy account cannot lift its own limits.
install -d -m 755 -o root -g root /home/rescue-deploy/.ssh
echo 'restrict,command="sudo -n /opt/rescue/deploy/receive \"\$SSH_ORIGINAL_COMMAND\"" $public rescue-deploy' > /home/rescue-deploy/.ssh/authorized_keys
chmod 644 /home/rescue-deploy/.ssh/authorized_keys
echo 'rescue-deploy ALL=(root) NOPASSWD: /opt/rescue/deploy/receive' > /etc/sudoers.d/.rescue-deploy
visudo -cqf /etc/sudoers.d/.rescue-deploy
chmod 440 /etc/sudoers.d/.rescue-deploy
mv /etc/sudoers.d/.rescue-deploy /etc/sudoers.d/rescue-deploy
SETUP
echo "The server accepts releases from this key: $key"
echo "Add the contents of that file to GitHub as the secret DEPLOY_SSH_KEY."
