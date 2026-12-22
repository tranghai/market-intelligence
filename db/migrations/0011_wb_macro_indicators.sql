-- =====================================================================
-- 0011: five more World Bank WDI series for the export brief's context.
-- Draft by Claude, 2026-12-22. Runs after 0010. Safe to run more than once,
-- and safe on a database that already has data: it adds indicators, mapping
-- rows and two config values, and changes no observation.
--
-- WDI (updated 16/12/2026) has 2022-2025 for all five; 2026 comes in 2027.
-- These give context (share of GDP, real growth, FDI). They do not replace
-- Customs figures for goods, and exports of goods AND services are a different
-- measure from merchandise exports (TX.VAL.MRCH.CD.WT).
-- Growth can be negative, so the non-negative rule now leaves out PCT series.
-- =====================================================================
INSERT INTO ref.indicators (indicator_code, name_vi, name_en, definition, default_unit_code, is_additive, topic,
                            sector_codes, external_codes) VALUES
 ('EXPORT_GS_VALUE_WDI', 'Xuat khau hang hoa va dich vu (WDI)', 'Exports of goods and services, current USD (WDI)',
  'National accounts: goods and services sold to the rest of the world', 'USD', true, 'trade', '{EXPORT}',
  '{"WB":"NE.EXP.GNFS.CD"}'),
 ('EXPORT_GS_PCT_GDP_WDI', 'Xuat khau hang hoa va dich vu, % GDP (WDI)', 'Exports of goods and services, % of GDP (WDI)',
  'Exports of goods and services divided by GDP', 'PCT', false, 'trade', '{EXPORT}',
  '{"WB":"NE.EXP.GNFS.ZS"}'),
 ('EXPORT_GS_GROWTH_WDI', 'Tang truong xuat khau hang hoa va dich vu (WDI)', 'Exports of goods and services, annual % growth (WDI)',
  'Real growth at constant prices, not the change in USD value', 'PCT', false, 'trade', '{EXPORT}',
  '{"WB":"NE.EXP.GNFS.KD.ZG"}'),
 ('GDP_VALUE_WDI', 'GDP gia hien hanh (WDI)', 'GDP, current USD (WDI)',
  'Gross domestic product at purchaser prices', 'USD', true, 'macro', '{EXPORT}',
  '{"WB":"NY.GDP.MKTP.CD"}'),
 ('FDI_NET_INFLOW_WDI', 'Von FDI vao rong (WDI)', 'Foreign direct investment, net inflows, BoP, current USD (WDI)',
  'Balance of payments: net FDI inflows (disbursed), not registered capital', 'USD', true, 'macro', '{EXPORT}',
  '{"WB":"BX.KLT.DINV.CD.WD"}')
ON CONFLICT (indicator_code) DO NOTHING;

UPDATE catalog.connector_configs c
SET config = jsonb_set(c.config, '{indicators}',
      (SELECT jsonb_agg(DISTINCT x ORDER BY x)
       FROM jsonb_array_elements_text(c.config->'indicators'
              || '["NE.EXP.GNFS.CD","NE.EXP.GNFS.ZS","NE.EXP.GNFS.KD.ZG","NY.GDP.MKTP.CD","BX.KLT.DINV.CD.WD"]'::jsonb) AS t(x)))
FROM catalog.source_datasets d
WHERE d.dataset_id = c.dataset_id AND d.dataset_code = 'WB_WDI_TRADE_VN';

INSERT INTO catalog.dataset_indicator_map
  (dataset_id, indicator_id, source_series_code, definition_note, basis, comparability_group, expected_gap_note)
SELECT d.dataset_id, i.indicator_id, v.series, v.definition, v.basis, v.grp, v.gap
FROM (VALUES
 ('EXPORT_GS_VALUE_WDI','NE.EXP.GNFS.CD','Exports of goods and services, national accounts','Current USD, annual','WDI_EXPORT_GS',
   'Includes services and uses national-accounts rules; higher than Customs goods exports, not comparable to them'),
 ('EXPORT_GS_PCT_GDP_WDI','NE.EXP.GNFS.ZS','Exports of goods and services as a share of GDP','Percent, annual','WDI_EXPORT_GS_PCT',NULL),
 ('EXPORT_GS_GROWTH_WDI','NE.EXP.GNFS.KD.ZG','Real growth of exports of goods and services','Percent, constant prices, annual','WDI_EXPORT_GS_GROWTH',
   'Volume growth; differs from the growth of USD values that Customs and NSO report'),
 ('GDP_VALUE_WDI','NY.GDP.MKTP.CD','GDP at current prices','Current USD, annual','WDI_GDP',NULL),
 ('FDI_NET_INFLOW_WDI','BX.KLT.DINV.CD.WD','Net FDI inflows, balance of payments','Current USD, annual','WDI_FDI_BOP',
   'BoP net inflows; differs from the FDI sector''s exports and from registered or disbursed capital that MPI reports')
) AS v(indicator_code, series, definition, basis, grp, gap)
JOIN catalog.source_datasets d ON d.dataset_code = 'WB_WDI_TRADE_VN'
JOIN ref.indicators i ON i.indicator_code = v.indicator_code
ON CONFLICT DO NOTHING;

UPDATE catalog.dq_rules r
SET params = COALESCE(r.params, '{}'::jsonb) || '{"except_units":["PCT"]}'::jsonb,
    description = 'No negative values (percent series such as growth may be negative)'
FROM catalog.source_datasets d
WHERE d.dataset_id = r.dataset_id AND d.dataset_code = 'WB_WDI_TRADE_VN' AND r.check_code = 'value_non_negative';

SELECT d.dataset_code, jsonb_array_length(c.config->'indicators') AS indicators,
       (SELECT count(*) FROM catalog.dataset_indicator_map m WHERE m.dataset_id = d.dataset_id) AS mapped
FROM catalog.connector_configs c JOIN catalog.source_datasets d USING (dataset_id)
WHERE d.dataset_code = 'WB_WDI_TRADE_VN';
