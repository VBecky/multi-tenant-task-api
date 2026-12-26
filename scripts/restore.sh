#!/bin/sh
# Restore into an EMPTY database, then run migrations + smoke tests.
# Never restore over production without the incident runbook in docs/operations.md.
set -eu
: "${DATABASE_URL:?set DATABASE_URL (migration role)}"
DUMP="${1:?usage: restore.sh <dump>}"
sha256sum -c "$DUMP.sha256"
pg_restore --no-owner --dbname="$DATABASE_URL" "$DUMP"
python manage.py migrate --noinput
python manage.py grant_app_role
