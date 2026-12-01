#!/usr/bin/env bash
# Runs on the droplet (deploy.sh starts it): swap in the code unpacked into /opt/trackbingo/src.new, back up, rebuild
# and restart, then wait until the app answers. The previous code is kept in src.old.
set -euo pipefail
commit=${1:-unknown}
cd /opt/trackbingo
echo "$commit" > src.new/DEPLOYED_COMMIT

if [ ! -f .env ]; then
  cp src.new/deploy/env.example .env
  chmod 600 .env
  rm -rf src && mv src.new src
  echo
  echo "Created /opt/trackbingo/.env. Fill in TUNNEL_TOKEN and MUSICBINGO_PUBLIC_URL"
  echo "(from your computer: ssh -t <droplet> nano /opt/trackbingo/.env), then run deploy.sh again."
  exit 3
fi
if ! grep -q '^TUNNEL_TOKEN=.' .env; then
  rm -rf src.new
  echo "TUNNEL_TOKEN is empty in /opt/trackbingo/.env. Fill it in, then run deploy.sh again." >&2
  exit 3
fi
keep=$(sed -n 's/^BACKUP_KEEP=\([0-9]*\).*/\1/p' .env | tail -1)

if [ -d src ] && trackbingo ps --status running --services 2>/dev/null | grep -qx musicbingo; then
  echo "== Backing up before the update"
  trackbingo exec -T musicbingo python -m app.backup create --out /backups --keep "${keep:-14}"
fi

rm -rf src.old
if [ -d src ]; then mv src src.old; fi
mv src.new src

echo "== Building and starting"
trackbingo up -d --build --remove-orphans

echo "== Waiting for the app to answer"
for _ in $(seq 1 30); do
  if curl -fsS -o /dev/null http://127.0.0.1:8000/static/styles.css; then
    trackbingo ps
    docker image prune -f >/dev/null
    echo
    echo "Track Bingo $commit is running."
    exit 0
  fi
  sleep 2
done
echo "The app did not answer within a minute. Recent logs:" >&2
trackbingo logs --tail 40 musicbingo >&2
exit 1
