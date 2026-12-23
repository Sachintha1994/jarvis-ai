#!/usr/bin/env bash
# Gets the first HTTPS certificate from Let's Encrypt, which is free. Run once, before the first
# start, when DOMAIN already points to this server and port 80 is open. Renewal is automatic.
# Usage: infrastructure/scripts/first-certificate.sh <your email address>
set -euo pipefail
cd "$(dirname "$0")/../.."
email=${1:?Give the address that Let\'s Encrypt may write to}
domain=$(docker compose config --format json | python3 -c 'import json, sys; print(json.load(sys.stdin)["services"]["web"]["environment"]["DOMAIN"])')
docker compose run --rm --no-deps -p 80:80 --entrypoint certbot certbot \
  certonly --standalone --non-interactive --agree-tos --email "$email" --domain "$domain"
