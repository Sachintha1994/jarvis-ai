#!/usr/bin/env bash
# Starts this version on the server, or updates to it. Keeps what is needed to go back.
set -euo pipefail
cd "$(dirname "$0")/../.."

[ -f .env ] || { echo "Copy infrastructure/server.env.example to .env first" >&2; exit 1; }
[ "$(stat -c %a .env)" = 600 ] || { echo "The .env holds secrets. First: chmod 600 .env" >&2; exit 1; }
docker compose config --quiet

if docker compose ps --status running --services | grep -qx api; then
  docker compose exec -T backup bash /backup.sh now before-update
  docker image tag jarvis-backend:latest jarvis-backend:previous
fi

docker compose build --pull
# Fails when a part does not become healthy
docker compose up --detach --wait --remove-orphans
docker compose ps
echo "Jarvis is running. To go back: infrastructure/scripts/rollback.sh"
