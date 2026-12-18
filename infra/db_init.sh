#!/usr/bin/env bash
# Build the database once, then create optional local logins.
# Draft by Claude, 2026-12-17. Linux and macOS version of db/build_db.ps1: run it
# on a host with psql, with PGHOST, PGPORT, PGUSER and PGPASSWORD set.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
DB="${MI_DB:-mi}"

if psql -XtAc "SELECT 1 FROM pg_database WHERE datname = '${DB}'" postgres | grep -q 1; then
  echo "Database ${DB} already exists, so the build is skipped."
  echo "To rebuild from scratch: dropdb ${DB}, then run this again."
else
  bash "${HERE}/../db/build_db.sh" "${DB}"
fi

# Optional login users. Each joins one group role and switches to it on login,
# because BYPASSRLS (mi_ingest) is not inherited through role membership.
psql -X -q -v ON_ERROR_STOP=1 -d "${DB}" \
  -v app_pw="${MI_APP_PASSWORD:-}" \
  -v ingest_pw="${MI_INGEST_PASSWORD:-}" \
  -v reviewer_pw="${MI_REVIEWER_PASSWORD:-}" \
  -v readonly_pw="${MI_READONLY_PASSWORD:-}" \
  -f "${HERE}/dev_logins.sql"
