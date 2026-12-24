#!/bin/bash
# Prepare a new Ubuntu 24.04 server. Run once as root. Safe to run again.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -qy docker.io docker-compose-v2 age rclone jq curl ufw unattended-upgrades cron
if [ ! -e /swapfile ]; then
  fallocate -l 1G /swapfile; chmod 600 /swapfile; mkswap /swapfile; swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi
# Containers keep running while a security update restarts Docker.
echo '{"live-restore": true}' > /etc/docker/daemon.json
systemctl reload docker
systemctl enable --now docker cron unattended-upgrades
# Key-only SSH. Everything except SSH and the web is closed.
printf 'PasswordAuthentication no\nPermitRootLogin prohibit-password\n' > /etc/ssh/sshd_config.d/10-rescue.conf
systemctl reload ssh
ufw allow OpenSSH; ufw allow 80/tcp; ufw allow 443/tcp; ufw --force enable
install -d -m 700 /opt/rescue
cat > /etc/cron.d/rescue <<'CRON'
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
* * * * * root /opt/rescue/deploy/rescue watch
17 */6 * * * root /opt/rescue/deploy/rescue backup scheduled
CRON
echo "Server ready"
