#!/usr/bin/env bash
# Goes back to the version and the data from just before the last deploy.sh.
# The database of now is kept under another name. Mail that arrived since is fetched again, but
# tasks and notes that were added since are only in that kept database.
set -euo pipefail
cd "$(dirname "$0")/../.."

docker image inspect jarvis-backend:previous >/dev/null || { echo "There is no earlier version here" >&2; exit 1; }
backup=$(docker compose exec -T backup sh -c 'ls /backups | grep "before-update.dump.gpg$" | tail -n 1')
[ -n "$backup" ] || { echo "There is no backup from before the update" >&2; exit 1; }

if [ "${1:-}" != --yes ]; then
  echo "This goes back to the data in $backup. To do it: $0 --yes"
  exit 1
fi

docker compose stop api worker operations
docker compose exec -T backup bash /backup.sh restore "$backup"
docker image tag jarvis-backend:previous jarvis-backend:latest
docker compose up --detach --wait --no-build
docker compose ps
