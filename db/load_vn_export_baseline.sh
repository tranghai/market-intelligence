#!/usr/bin/env bash
# Load vn_export_long.csv (Viet Nam exports 2022-2025) into obs.trade_flows.
# Draft by Claude, 2026-12-19. Usage:
#   db/load_vn_export_baseline.sh path/to/vn_export_long.csv [dbname]
#   ALLOW_PENDING=1 db/load_vn_export_baseline.sh ...   # load before the sources are approved
# Uses the usual libpq settings (PGHOST, PGPORT, PGUSER, PGPASSWORD).
# Runs loaders/vn_export_baseline/prepare.sql, then load_1_stage.sql, the CSV rows
# and load_2_apply.sql in one psql session and one transaction.
set -euo pipefail
CSV="${1:?usage: db/load_vn_export_baseline.sh path/to/vn_export_long.csv [dbname]}"
DB="${2:-mi}"
HERE="$(cd "$(dirname "$0")" && pwd)"
[ -f "$CSV" ] || { echo "No such file: $CSV" >&2; exit 1; }

SHA="$(sha256sum "$CSV" | cut -d' ' -f1)"
SIZE="$(wc -c < "$CSV" | tr -d ' ')"
ALLOW="false"; [ "${ALLOW_PENDING:-0}" = "1" ] && ALLOW="true"

# The CSV rows go into a small SQL file after a COPY ... FROM STDIN line, because
# psql's \copy cannot take a file name from a variable.
DATA="$(mktemp)"
trap 'rm -f "$DATA"' EXIT
{
  echo "COPY _stg FROM STDIN WITH (FORMAT csv);"
  tail -n +2 "$CSV" | tr -d '\r' | grep -v '^$'
  printf '%s\n' '\.'
} > "$DATA"

echo "== prepare.sql"
psql -X -q -v ON_ERROR_STOP=1 -d "$DB" -f "$HERE/loaders/vn_export_baseline/prepare.sql"
echo "== load ($CSV, sha256 ${SHA:0:12}...)"
psql -X -q -v ON_ERROR_STOP=1 -d "$DB" \
  -v sha256="$SHA" -v byte_size="$SIZE" -v allow_pending="$ALLOW" \
  -f "$HERE/loaders/vn_export_baseline/load_1_stage.sql" \
  -f "$DATA" \
  -f "$HERE/loaders/vn_export_baseline/load_2_apply.sql"
