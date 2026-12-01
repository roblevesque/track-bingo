#!/usr/bin/env bash
# Runs on the droplet every night (cron, set up by setup-droplet.sh), or by hand: a consistent backup of the database,
# clips, logos and session key into /opt/trackbingo/backups, keeping the newest BACKUP_KEEP. If BACKUP_REMOTE is set in
# .env, the folder is then copied there with rclone (configure a remote first with `rclone config`).
set -euo pipefail
cd /opt/trackbingo
setting() { sed -n "s/^$1=//p" .env | tail -1; }
keep=$(setting BACKUP_KEEP); remote=$(setting BACKUP_REMOTE)
echo "== $(date -u '+%Y-%m-%d %H:%M UTC')"
trackbingo exec -T musicbingo python -m app.backup create --out /backups --keep "${keep:-14}"
if [ -n "$remote" ]; then
  rclone copy /opt/trackbingo/backups "$remote"
  echo "Copied to $remote"
fi
