#!/usr/bin/env bash
# Clear the cooldown of email actions in the LOCAL database, to test again right away.
#
#   scripts/clear-cooldown.sh alice@example.com   # one address
#   scripts/clear-cooldown.sh                     # every contact
#
# It only reaches the PostgreSQL of `compose.yml` (through `docker compose exec`), never the
# database of DISPYTCHR_DATABASE_URL, which may be a real one.
# Only successful attempts start a cooldown, so only those are deleted: requests, contacts,
# consents and the other attempts stay.
set -euo pipefail

usage() { sed -n '2,5p' "$0" | sed 's/^# \{0,1\}//'; }
if [[ ${1:-} == -h || ${1:-} == --help ]]; then
    usage
    exit 0
fi
if [[ $# -gt 1 ]]; then
    usage >&2
    exit 2
fi
email="${1:-}"

cd "$(dirname "$0")/.."

# Starts the database if it is stopped (after `make down`); does nothing if it runs.
docker compose up -d --wait db

# The address is a psql variable, never pasted into the SQL. It is normalized like
# dispytchr does (trimmed, lowercase).
docker compose exec -T db psql -U dispytchr -d dispytchr -v ON_ERROR_STOP=1 -v email="$email" <<'SQL'
DELETE FROM action_attempts a
USING customer_requests r, contacts c
WHERE a.request_id = r.id
  AND r.contact_id = c.id
  AND a.outcome = 'succeeded'
  AND (:'email' = '' OR c.email = lower(trim(:'email')));
SQL
