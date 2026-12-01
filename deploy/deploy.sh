#!/usr/bin/env bash
# Put the committed code on the droplet and (re)start Track Bingo. Run from the repository on your computer:
#
#   deploy/deploy.sh root@DROPLET_IP            deploys the current commit (HEAD)
#   deploy/deploy.sh root@DROPLET_IP abc1234    deploys an older commit, to roll back
#
# Only committed files are sent (uncommitted edits stay on your computer). A backup is taken before the update.
# The first run creates /opt/trackbingo/.env from env.example and stops, so you can fill it in.
set -euo pipefail

host=${1:?usage: deploy/deploy.sh user@droplet [commit]}
ref=${2:-HEAD}
cd "$(git rev-parse --show-toplevel)"
commit=$(git rev-parse --short "$ref^{commit}")
if [ "$ref" = HEAD ] && [ -n "$(git status --porcelain)" ]; then
  echo "Note: you have uncommitted changes; they are not deployed. Deploying commit $commit."
fi

echo "== Sending $commit to $host"
git archive --format=tar "$commit" |
  ssh "$host" 'set -e; cd /opt/trackbingo; rm -rf src.new; mkdir src.new; tar -x -C src.new'
ssh "$host" "bash /opt/trackbingo/src.new/deploy/remote-update.sh $commit"
