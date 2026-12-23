#!/usr/bin/env bash
# Encrypted database backups. Runs in the "backup" service.
#   loop            one backup a day, also after the computer was off
#   now [name]      one more, for example before an update
#   check <file>    can it be opened and read to the end?
#   restore <file>  puts it in place. The database of before is kept under another name.
set -euo pipefail
umask 077

DIR=/backups
KEEP=14
NAME='jarvis-*.dump.gpg'
DATABASE=$PGDATABASE

fail() { echo "backup: $*" >&2; exit 1; }

[ "${#BACKUP_PASSPHRASE}" -ge 16 ] || fail "Set BACKUP_PASSPHRASE in .env, with at least 16 characters"
GNUPGHOME=$(mktemp -d)
export GNUPGHOME
trap 'rm -rf "${GNUPGHOME:?}"' EXIT

crypt() { gpg --batch --quiet --yes --pinentry-mode loopback --passphrase-fd 3 "$@" 3<<<"$BACKUP_PASSPHRASE"; }

path() {
  local file="$DIR/${1##*/}"
  [ -f "$file" ] || fail "There is no $file"
  echo "$file"
}

check() {
  # gpg refuses a file that was changed, and pg_restore one that was cut short
  crypt --decrypt "$1" | pg_restore --file=/dev/null || fail "$1 cannot be read"
}

make() {
  local file
  file="$DIR/jarvis-$(date -u +%Y%m%dT%H%M%SZ)${1:+-$1}.dump.gpg"
  pg_dump --format=custom | crypt --symmetric --cipher-algo AES256 --output "$file.part" || fail "pg_dump failed"
  check "$file.part"
  mv "$file.part" "$file"
  # Only files with this name are counted, and the newest stay
  find "$DIR" -maxdepth 1 -name "$NAME" -printf '%f\n' | sort -r | tail -n "+$((KEEP + 1))" |
    while read -r old; do rm -f -- "${DIR:?}/${old:?}" "${DIR:?}/${old:?}.copied"; done
  echo "backup: ${file##*/}, $(stat -c %s "$file") bytes, checked"
}

restore() {
  local file before
  file=$(path "$1")
  before="${DATABASE}_before_$(date -u +%Y%m%d%H%M%S)"
  [ "$(psql -d postgres -Atc "SELECT count(*) FROM pg_stat_activity WHERE datname = '$DATABASE'")" = 0 ] ||
    fail "Jarvis is still using the database. First: docker compose stop api worker operations"
  check "$file"
  # Left over from a restore that was stopped. It never held anything else.
  psql -qd postgres -c "DROP DATABASE IF EXISTS \"${DATABASE}_restoring\"" 2>/dev/null
  createdb --maintenance-db=postgres --template=template0 "${DATABASE}_restoring"
  crypt --decrypt "$file" | pg_restore --exit-on-error --dbname="${DATABASE}_restoring" || fail "Restoring failed. Nothing was changed"
  psql -qd postgres --single-transaction -v ON_ERROR_STOP=1 \
    -c "ALTER DATABASE \"$DATABASE\" RENAME TO \"$before\"" \
    -c "ALTER DATABASE \"${DATABASE}_restoring\" RENAME TO \"$DATABASE\""
  echo "backup: ${file##*/} is in place. The database of before is now called $before"
}

case "${1:-}" in
  now) make "${2:-}" ;;
  check) check "$(path "${2:?file}")"; echo "backup: $2 is complete" ;;
  restore) restore "${2:?file}" ;;
  loop)
    trap 'exit 0' TERM INT
    while true; do
      if [ -z "$(find "$DIR" -maxdepth 1 -name "$NAME" -mmin -1380 -print -quit)" ]; then
        # Another copy of this script, so that a failure does not stop the loop
        bash "$0" now || echo "backup: failed, trying again in an hour" >&2
      fi
      sleep 3600 & wait $!
    done
    ;;
  *) fail "Use loop, now, check or restore" ;;
esac
