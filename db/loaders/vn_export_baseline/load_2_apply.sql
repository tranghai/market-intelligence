-- Second part of the Viet Nam export baseline load. Draft by Claude, 2026-12-19.
-- Runs in the same psql session after load_1_stage.sql and the COPY of the CSV rows;
-- see load_1_stage.sql for what it does. The transaction opened there commits here.
\set ON_ERROR_STOP 1

-- Fixed mappings ---------------------------------------------------------
CREATE TEMP TABLE _layer (layer text PRIMARY KEY, dataset_code text NOT NULL) ON COMMIT DROP;
INSERT INTO _layer VALUES
 ('VN_CUSTOMS','VN_CUSTOMS_TRADE_MONTHLY'),
 ('COMTRADE_VN_REPORTED','UNCOMTRADE_VN_REPORTED'),
 ('COMTRADE_MIRROR','UNCOMTRADE_PARTNER_MIRROR'),
 ('MOIT_REPORT','VN_MOIT_XNK_ANNUAL_REPORT'),
 ('NSO','VN_NSO_TRADE_ANNUAL');

-- One release per source document and year. Dates are the source's publication
-- date where known; otherwise the date the figures were read (said in the note).
CREATE TEMP TABLE _src (source_key text PRIMARY KEY, release_date date NOT NULL, note text NOT NULL) ON COMMIT DROP;
INSERT INTO _src VALUES
 ('CUS25',   '2026-05-18','Customs table 020.T, 12/2025 official, year to date (printed 18/05/2026)'),
 ('CUS23',   '2024-01-09','Customs table 020.T, 12/2023 preliminary, year to date (printed 09/01/2024)'),
 ('CUSART25','2026-01-10','Customs 2025 preliminary total as reported by Tap chi Thue Hai quan, 10/01/2026'),
 ('NSO24',   '2025-01-07','NSO article on 2024 goods trade, 07/01/2025; markets rounded to 0.1 bn USD'),
 ('MOIT24',  '2026-12-19','MOIT Bao cao XNK Viet Nam 2024, tables 2, 8, 9, 10, 16, 17; date is when read, publication date not recorded'),
 ('MOIT25',  '2026-12-18','MOIT Bao cao XNK Viet Nam 2025, table 2.5; date is when read, publication date not recorded'),
 ('CTVN',    '2026-12-19','UN Comtrade preview API, Viet Nam as reporter; date pulled'),
 ('CTMIR',   '2026-12-19','UN Comtrade preview API, partners as reporter; date pulled. Canada reports imports FOB.');

CREATE TEMP TABLE _grp (product_code text PRIMARY KEY, customs_code text NOT NULL) ON COMMIT DROP;
INSERT INTO _grp VALUES
 ('G_CAFE','COFFEE'), ('G_THUYSAN','SEAFOOD'), ('G_DIENTHOAI','PHONES'), ('G_MAYTINH','ELECTRONICS'),
 ('G_DETMAY','TEXTILES'), ('G_MAYMOC','MACHINERY'), ('G_GIAYDEP','FOOTWEAR'), ('G_GO','WOOD'),
 ('G_HATDIEU','CASHEW'), ('G_GAO','RICE'), ('G_HATTIEU','PEPPER'), ('G_RAUQUA','FRUIT_VEG');

-- Resolve every row to ids ---------------------------------------------------
CREATE TEMP TABLE _r ON COMMIT DROP AS
SELECT s.*, d.dataset_id, d.dataset_code, d.license_status::text AS license_status,
       mk.geo_id AS market_geo_id, vn.geo_id AS vnm_geo_id,
       COALESCE(hs.class_id, cg.class_id) AS class_id,
       x.release_date, x.note AS release_note,
       (s.status = 'so_bo') AS is_prelim
FROM _stg s
LEFT JOIN _layer l USING (layer)
LEFT JOIN catalog.source_datasets d ON d.dataset_code = l.dataset_code
LEFT JOIN _src x USING (source_key)
LEFT JOIN LATERAL (
  SELECT g.geo_id FROM ref.geographies g
  WHERE (s.partner_iso3 = 'WLD' AND g.code_system = 'MI_AGG' AND g.code = 'WLD')
     OR (g.code_system = 'ISO3166' AND g.code = s.partner_iso3 AND g.valid_to IS NULL)
  ORDER BY g.valid_from DESC LIMIT 1) mk ON true
CROSS JOIN LATERAL (SELECT geo_id FROM ref.geographies WHERE code_system = 'ISO3166' AND code = 'VNM' AND valid_to IS NULL) vn
LEFT JOIN _grp gp ON gp.product_code = s.product_code
LEFT JOIN ref.classification_codes cg ON cg.system_code = 'VN_CUSTOMS_GOODS' AND cg.code = gp.customs_code
LEFT JOIN ref.classification_codes hs ON hs.system_code = 'HS2022' AND hs.code = s.product_code AND gp.product_code IS NULL;

-- Checks: stop before writing anything --------------------------------------
DO $$
DECLARE n int; bad text;
BEGIN
  SELECT count(*) INTO n FROM _r;
  IF n = 0 THEN RAISE EXCEPTION 'The CSV has no rows.'; END IF;

  SELECT string_agg(DISTINCT format('%s (%s)', layer, source_key), ', ') INTO bad
  FROM _r WHERE dataset_id IS NULL OR release_date IS NULL;
  IF bad IS NOT NULL THEN
    RAISE EXCEPTION 'Unknown layer or source_key: %. Run prepare.sql first, or add the mapping in load.sql.', bad;
  END IF;

  SELECT string_agg(DISTINCT partner_iso3, ', ') INTO bad FROM _r WHERE market_geo_id IS NULL;
  IF bad IS NOT NULL THEN RAISE EXCEPTION 'Markets not in ref.geographies: %', bad; END IF;

  SELECT string_agg(DISTINCT product_code, ', ') INTO bad FROM _r WHERE class_id IS NULL;
  IF bad IS NOT NULL THEN RAISE EXCEPTION 'Product codes with no classification code: %', bad; END IF;

  SELECT count(*) INTO n FROM _r WHERE value_usd IS NULL OR value_usd < 0 OR year NOT BETWEEN 2000 AND 2100;
  IF n > 0 THEN RAISE EXCEPTION '% rows have no value, a negative value or a bad year.', n; END IF;

  SELECT string_agg(k, ', ') INTO bad FROM (
    SELECT format('%s/%s/%s/%s', year, layer, partner_iso3, product_code) AS k
    FROM _r GROUP BY year, layer, partner_iso3, product_code HAVING count(*) > 1 LIMIT 10) t;
  IF bad IS NOT NULL THEN RAISE EXCEPTION 'The same figure appears twice: %', bad; END IF;

  SELECT string_agg(DISTINCT format('%s (%s)', dataset_code, license_status), ', ') INTO bad
  FROM _r WHERE license_status <> 'APPROVED';
  IF bad IS NOT NULL THEN
    IF current_setting('mi.allow_pending') = 'true' THEN
      RAISE NOTICE 'Loading figures from sources that are not approved yet: %. Views that require APPROVED will leave them out.', bad;
    ELSE
      RAISE EXCEPTION 'These sources are not approved yet: %. Approve them with catalog.approve_dataset(...), or run again with -AllowPending (Windows) or ALLOW_PENDING=1.', bad;
    END IF;
  END IF;
END $$;

-- Raw asset: the CSV file itself ---------------------------------------------
INSERT INTO ingest.raw_assets (dataset_id, object_key, sha256, content_type, byte_size, fetched_at)
SELECT d.dataset_id,
       'raw/mi_research/MI_VN_EXPORT_BASELINE/' || :'sha256' || '/vn_export_long.csv',
       :'sha256', 'text/csv', :'byte_size'::bigint, now()
FROM catalog.source_datasets d WHERE d.dataset_code = 'MI_VN_EXPORT_BASELINE'
ON CONFLICT DO NOTHING;

CREATE TEMP TABLE _asset ON COMMIT DROP AS
SELECT a.raw_asset_id, a.object_key FROM ingest.raw_assets a
JOIN catalog.source_datasets d USING (dataset_id)
WHERE d.dataset_code = 'MI_VN_EXPORT_BASELINE' AND a.sha256 = :'sha256';

-- Releases -------------------------------------------------------------------
INSERT INTO obs.dataset_releases (dataset_id, release_date, reference_period, is_preliminary, raw_asset_id, notes)
SELECT r.dataset_id, r.release_date, r.year::text, bool_or(r.is_prelim), (SELECT raw_asset_id FROM _asset), min(r.release_note)
FROM _r r
GROUP BY r.dataset_id, r.release_date, r.year
ON CONFLICT (dataset_id, release_date, reference_period) DO NOTHING;

-- Trade flows ------------------------------------------------------------------
CREATE TEMP TABLE _f ON COMMIT DROP AS
SELECT r.dataset_id, r.dataset_code,
       CASE WHEN r.layer = 'COMTRADE_MIRROR' THEN r.market_geo_id ELSE r.vnm_geo_id END AS reporter_geo_id,
       CASE WHEN r.layer = 'COMTRADE_MIRROR' THEN r.vnm_geo_id ELSE r.market_geo_id END AS partner_geo_id,
       CASE WHEN r.layer = 'COMTRADE_MIRROR' THEN 'M' ELSE 'X' END AS flow_code,
       r.class_id, make_date(r.year, 1, 1) AS period_start, make_date(r.year, 12, 31) AS period_end,
       round(r.value_usd, 2) AS value_usd, r.net_weight_kg, r.is_prelim, rel.release_id,
       cur.flow_id AS cur_flow_id, cur.trade_value_usd AS cur_value, cur.revision_no AS cur_revision
FROM _r r
JOIN obs.dataset_releases rel
  ON rel.dataset_id = r.dataset_id AND rel.release_date = r.release_date AND rel.reference_period = r.year::text
LEFT JOIN LATERAL (
  SELECT t.flow_id, t.trade_value_usd, t.revision_no FROM obs.trade_flows t
  WHERE t.dataset_id = r.dataset_id
    AND t.reporter_geo_id = CASE WHEN r.layer = 'COMTRADE_MIRROR' THEN r.market_geo_id ELSE r.vnm_geo_id END
    AND t.partner_geo_id  = CASE WHEN r.layer = 'COMTRADE_MIRROR' THEN r.vnm_geo_id ELSE r.market_geo_id END
    AND t.flow_code = CASE WHEN r.layer = 'COMTRADE_MIRROR' THEN 'M' ELSE 'X' END
    AND t.class_id = r.class_id AND t.period_start = make_date(r.year, 1, 1)
    AND t.frequency = 'Y' AND t.dimensions = '{}'::jsonb AND t.is_latest
  ORDER BY t.revision_no DESC LIMIT 1) cur ON true;

UPDATE obs.trade_flows t SET is_latest = false
FROM _f f WHERE t.flow_id = f.cur_flow_id AND f.cur_value IS DISTINCT FROM f.value_usd;

INSERT INTO obs.trade_flows
  (dataset_id, reporter_geo_id, partner_geo_id, flow_code, class_id, period_start, period_end, frequency,
   trade_value_usd, net_weight_kg, release_id, revision_no, is_latest, raw_asset_id, is_preliminary)
SELECT f.dataset_id, f.reporter_geo_id, f.partner_geo_id, f.flow_code, f.class_id, f.period_start, f.period_end, 'Y',
       f.value_usd, f.net_weight_kg, f.release_id, COALESCE(f.cur_revision + 1, 0), true,
       (SELECT raw_asset_id FROM _asset), f.is_prelim
FROM _f f
WHERE f.cur_flow_id IS NULL OR f.cur_value IS DISTINCT FROM f.value_usd;

-- Evidence for the rows just written, so they can be cited (migration 0014) --------
SELECT evidence.cover_numbers(x.dataset_id) AS evidence_rows_added FROM (SELECT DISTINCT dataset_id FROM _f) x;

-- Summary ------------------------------------------------------------------------
\echo
\echo 'Raw asset (upload the CSV to the mi-raw bucket under this key to keep the original):'
SELECT object_key FROM _asset;
SELECT dataset_code,
       count(*) FILTER (WHERE cur_flow_id IS NULL)                       AS new_rows,
       count(*) FILTER (WHERE cur_flow_id IS NOT NULL AND cur_value IS DISTINCT FROM value_usd) AS revised_rows,
       count(*) FILTER (WHERE cur_flow_id IS NOT NULL AND cur_value = value_usd) AS unchanged_rows
FROM _f GROUP BY dataset_code ORDER BY dataset_code;

COMMIT;
