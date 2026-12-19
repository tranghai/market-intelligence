-- =====================================================================
-- Load vn_export_long.csv (Viet Nam exports 2022-2025) into obs.trade_flows.
-- Draft by Claude, 2026-12-19. Run it through db/load_vn_export_baseline.ps1
-- (Windows) or db/load_vn_export_baseline.sh. They call psql once with three
-- files in one session: load_1_stage.sql (this part), a generated file with
-- "COPY _stg FROM STDIN" and the CSV rows, then load_2_apply.sql. Variables:
--   sha256         SHA-256 of the CSV file, lower-case hex
--   byte_size      size of the CSV file in bytes
--   allow_pending  'true' to load rows whose source is not APPROVED yet
--
-- One transaction: any error loads nothing.
-- Mapping:
--   Viet Nam side (VN_CUSTOMS, MOIT_REPORT, NSO, COMTRADE_VN_REPORTED):
--     reporter VNM, partner = market, flow X
--   COMTRADE_MIRROR: reporter = market, partner VNM, flow M
--   Year rows: period 01-01 to 12-31, frequency Y; status so_bo -> is_preliminary.
-- Running the same file again changes nothing. A row whose value changed gets
-- a new revision; the old one stays with is_latest = false.
-- =====================================================================
\set ON_ERROR_STOP 1
\if :{?sha256}
\else
  \echo 'Run this through db/load_vn_export_baseline.ps1 or .sh'
  \quit
\endif
SELECT set_config('mi.allow_pending', :'allow_pending', false) \gset ignore_

BEGIN;

CREATE TEMP TABLE _stg (
  year int, layer text, source_key text, partner_iso3 text, partner_vi text,
  product_code text, product_label text, value_usd numeric, net_weight_kg numeric,
  valuation text, status text, source text, source_url text, retrieved text, note text
) ON COMMIT DROP;

