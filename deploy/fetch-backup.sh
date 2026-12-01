#!/usr/bin/env bash
# Copy the droplet's newest backup to this computer (into ./backups/), so a copy lives off the server:
#
#   deploy/fetch-backup.sh root@DROPLET_IP
#
# Add --now to take a fresh backup first.
set -euo pipefail
host=${1:?usage: deploy/fetch-backup.sh user@droplet [--now]}
if [ "${2:-}" = --now ]; then ssh "$host" /opt/trackbingo/src/deploy/backup.sh; fi
latest=$(ssh "$host" 'ls -1t /opt/trackbingo/backups/musicbingo-backup-*.tar.gz 2>/dev/null | head -1')
[ -n "$latest" ] || { echo "No backups on $host yet. Try: deploy/fetch-backup.sh $host --now" >&2; exit 1; }
mkdir -p backups
scp "$host:$latest" backups/
echo "Saved backups/$(basename "$latest"). It holds every song and the session key: keep it somewhere private."
