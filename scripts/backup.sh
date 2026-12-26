#!/bin/sh
# Encrypted-at-rest is the storage layer's job; this produces a custom-format
# dump and a checksum. Schedule daily, retain per docs/operations.md.
set -eu
: "${DATABASE_URL:?set DATABASE_URL (migration/read role)}"
OUT="${1:-backup-$(date -u +%Y%m%dT%H%M%SZ).dump}"
pg_dump --format=custom --no-owner "$DATABASE_URL" > "$OUT"
sha256sum "$OUT" > "$OUT.sha256"
echo "Wrote $OUT"
