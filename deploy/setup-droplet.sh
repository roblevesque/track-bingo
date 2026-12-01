#!/usr/bin/env bash
# Prepare a fresh Ubuntu droplet for Track Bingo. Run it once, from your computer:
#
#   ssh root@DROPLET_IP 'bash -s' < deploy/setup-droplet.sh
#
# It installs Docker, turns on automatic security updates and a firewall (SSH only: the Cloudflare Tunnel needs no
# open ports), adds swap, limits Docker's log size, makes /opt/trackbingo, installs the `trackbingo` command and a
# nightly backup. Safe to run again.
set -euo pipefail

[ "$(id -u)" -eq 0 ] || { echo "Run this as root." >&2; exit 1; }
. /etc/os-release
[ "${ID:-}" = ubuntu ] || { echo "This script expects Ubuntu (found ${PRETTY_NAME:-unknown})." >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive

echo "== System updates"
apt-get update -q
apt-get upgrade -yq
apt-get install -yq ca-certificates curl ufw unattended-upgrades rclone
dpkg-reconfigure -f noninteractive unattended-upgrades

echo "== Docker"
if ! command -v docker >/dev/null || ! docker compose version >/dev/null 2>&1; then
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -yq docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
if [ ! -f /etc/docker/daemon.json ]; then
  # Containers' logs would otherwise grow until the disk is full.
  echo '{"log-driver": "local", "log-opts": {"max-size": "10m", "max-file": "3"}}' > /etc/docker/daemon.json
  systemctl restart docker
fi
systemctl enable --now docker

echo "== Swap (helps a 1 GB droplet build the image)"
if ! swapon --show | grep -q .; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

echo "== Firewall: SSH only"
ufw allow OpenSSH
ufw --force enable

echo "== Folders and the trackbingo command"
mkdir -p /opt/trackbingo/backups
chown 10001:10001 /opt/trackbingo/backups   # the app runs as uid 10001 inside its container
chmod 750 /opt/trackbingo/backups
cat > /usr/local/bin/trackbingo <<'EOF'
#!/usr/bin/env bash
# docker compose for Track Bingo, e.g. `trackbingo ps`, `trackbingo logs -f musicbingo`, `trackbingo restart`.
exec docker compose -f /opt/trackbingo/src/deploy/compose.yaml --env-file /opt/trackbingo/.env "$@"
EOF
chmod 755 /usr/local/bin/trackbingo

echo "== Nightly backup (09:00 UTC, early morning in the Americas)"
cat > /etc/cron.d/trackbingo-backup <<'EOF'
0 9 * * * root [ -x /opt/trackbingo/src/deploy/backup.sh ] && /opt/trackbingo/src/deploy/backup.sh >> /var/log/trackbingo-backup.log 2>&1
EOF
cat > /etc/logrotate.d/trackbingo-backup <<'EOF'
/var/log/trackbingo-backup.log {
  monthly
  rotate 6
  compress
  missingok
  notifempty
}
EOF

echo
echo "Droplet ready. Next, from your computer: deploy/deploy.sh root@$(hostname -I | awk '{print $1}')"
