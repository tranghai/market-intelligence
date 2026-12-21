-- =====================================================================
-- 0007: Comtrade, Viet Nam as reporter, limited to the tracked markets.
-- Draft by Claude, 2026-12-21. Runs after 0006. Safe to run more than once,
-- and safe on a database that already has data: it changes one config row.
--
-- The first real run (2026-12-21) asked for every partner: about 220 partners
-- x 15 HS codes per year, so the public preview stopped at 500 rows and most
-- partners were not in ref.geographies anyway. Now the call names World (0)
-- and the 19 markets in ref.geographies, 20 partners x 15 codes = 300 rows a
-- year at most, under the preview's 500 even without COMTRADE_API_KEY.
-- Codes are Comtrade's (partnerAreas.json): India is 699, USA 842, and Taiwan
-- is reported as 490 "Other Asia, nes".
-- =====================================================================
UPDATE catalog.connector_configs c
SET config = c.config || jsonb_build_object(
      'partnerCode',
      '0,842,156,392,410,528,276,380,724,56,826,36,124,12,344,699,608,643,764,490')
FROM catalog.source_datasets d
WHERE d.dataset_id = c.dataset_id AND d.dataset_code = 'UNCOMTRADE_VN_REPORTED';

SELECT d.dataset_code, c.config->>'partnerCode' AS partners,
       jsonb_array_length(c.config->'cmdCode') AS hs_codes
FROM catalog.connector_configs c JOIN catalog.source_datasets d USING (dataset_id)
WHERE d.dataset_code = 'UNCOMTRADE_VN_REPORTED';
