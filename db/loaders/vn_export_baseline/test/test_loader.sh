#!/usr/bin/env bash
# Test the Viet Nam export baseline loader on a built database (CI and local).
# Draft by Claude, 2026-12-19. Usage: db/loaders/vn_export_baseline/test/test_loader.sh dbname
# Uses a fixture with 8 synthetic rows, one per source and layer; the values are made up.
set -euo pipefail
DB="${1:?usage: test_loader.sh dbname}"
HERE="$(cd "$(dirname "$0")" && pwd)"
LOADER="$HERE/../../../load_vn_export_baseline.sh"
FIX="$HERE/fixture.csv"
q() { psql -X -tA -v ON_ERROR_STOP=1 -d "$DB" -c "$1"; }
fail() { echo "FAIL: $1" >&2; exit 1; }

echo "1. refuses sources that are not approved"
if "$LOADER" "$FIX" "$DB" >/dev/null 2>&1; then fail "loaded without approval"; fi
[ "$(q 'SELECT count(*) FROM obs.trade_flows')" = "0" ] || fail "rows written by a refused load"
echo "PASS"

echo "2. loads 8 rows with ALLOW_PENDING=1"
ALLOW_PENDING=1 "$LOADER" "$FIX" "$DB" >/dev/null
[ "$(q 'SELECT count(*) FROM obs.trade_flows WHERE is_latest')" = "8" ] || fail "expected 8 rows"
[ "$(q 'SELECT count(*) FROM obs.trade_flows WHERE is_preliminary')" = "3" ] || fail "expected 3 preliminary rows"
echo "PASS"

echo "3. mirror rows are the market reporting imports from Viet Nam"
[ "$(q "SELECT r.code||'>'||p.code||':'||t.flow_code FROM obs.trade_flows t
         JOIN ref.geographies r ON r.geo_id = t.reporter_geo_id JOIN ref.geographies p ON p.geo_id = t.partner_geo_id
         JOIN ref.classification_codes c ON c.class_id = t.class_id WHERE c.code = '080132'")" = "THA>VNM:M" ] || fail "mirror direction"
[ "$(q "SELECT count(*) FROM obs.trade_flows t JOIN ref.geographies r ON r.geo_id = t.reporter_geo_id
         WHERE r.code = 'VNM' AND t.flow_code = 'X'")" = "6" ] || fail "expected 6 Viet Nam-side export rows"
echo "PASS"

echo "4. every row has a release and the raw asset"
[ "$(q 'SELECT count(*) FROM obs.trade_flows t JOIN obs.dataset_releases r USING (release_id) JOIN ingest.raw_assets a ON a.raw_asset_id = t.raw_asset_id')" = "8" ] || fail "lineage"
echo "PASS"

echo "5. a second run changes nothing"
ALLOW_PENDING=1 "$LOADER" "$FIX" "$DB" >/dev/null
[ "$(q 'SELECT count(*) FROM obs.trade_flows')" = "8" ] || fail "second run added rows"
echo "PASS"

echo "6. a changed value becomes revision 1 and the old row is kept"
TMP="$(mktemp --suffix=.csv)"; trap 'rm -f "$TMP"' EXIT
sed 's/,1000000,,FOB,so_bo/,1100000,,FOB,so_bo/' "$FIX" > "$TMP"
ALLOW_PENDING=1 "$LOADER" "$TMP" "$DB" >/dev/null
[ "$(q 'SELECT count(*) FROM obs.trade_flows')" = "9" ] || fail "expected 9 rows with the revision"
[ "$(q "SELECT revision_no||':'||trade_value_usd FROM obs.trade_flows t JOIN ref.classification_codes c USING (class_id)
         WHERE c.code = 'COFFEE' AND t.is_latest")" = "1:1100000.00" ] || fail "latest revision"
[ "$(q 'SELECT count(*) FROM ingest.raw_assets')" = "2" ] || fail "expected one raw asset per file version"
echo "PASS"

echo "7. every latest row has evidence"
[ "$(q "SELECT count(*) FROM obs.trade_flows t WHERE t.is_latest AND NOT EXISTS
         (SELECT 1 FROM evidence.evidence_items e WHERE e.kind = 'trade_flow' AND e.target_id = t.flow_id)")" = "0" ] || fail "rows without evidence"
echo "PASS"
echo "All loader tests passed."
