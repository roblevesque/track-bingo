#!/usr/bin/env bash
# Move your existing library and games onto the droplet: backs up a local data folder (default ./data), copies it over
# and restores it there. Whatever the droplet had is moved aside into a before-restore-<time> folder, not deleted.
#
#   deploy/copy-data.sh root@DROPLET_IP [path/to/data]
#
# Run deploy.sh first, so the app exists on the droplet.
set -euo pipefail
host=${1:?usage: deploy/copy-data.sh user@droplet [data folder]}
data=${2:-data}
cd "$(git rev-parse --show-toplevel)"
[ -f "$data/bingo.db3" ] || { echo "No bingo.db3 in $data." >&2; exit 1; }

read -r -p "Replace the data on $host with $data? Its current data is moved aside, not deleted. [y/N] " answer
[ "$answer" = y ] || [ "$answer" = Y ] || { echo "Nothing changed."; exit 0; }

out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
uv run python -m app.backup create --data-dir "$data" --out "$out"
archive=$(ls "$out"/musicbingo-backup-*.tar.gz)
name="uploaded-$(basename "$archive")"
echo "== Copying $name ($(du -h "$archive" | cut -f1))"
scp "$archive" "$host:/opt/trackbingo/backups/$name"
ssh "$host" "set -e
chown 10001:10001 /opt/trackbingo/backups/$name
trackbingo stop musicbingo
trackbingo run --rm --no-deps musicbingo python -m app.backup restore /backups/$name --data-dir /data --force
trackbingo start musicbingo
rm /opt/trackbingo/backups/$name
echo 'Restored. Log in with your usual accounts.'"
