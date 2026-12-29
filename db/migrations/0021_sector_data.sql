-- =====================================================================
-- 0021: First figures for the other three industries: maritime, e-commerce, food and beverage service.
-- Draft by Claude, 2026-12-29. Runs after 0020. Safe to run more than once, and safe on a database that has data.
--
-- Two kinds of source:
--   * WB_WDI_SECTORS: World Bank series for Viet Nam and five neighbours, through the connector that exists already.
--   * *_FIGURES: totals that an agency gives in a statement, not in a table a program can read. A person copies them into
--     registry/sector_figures.yaml with the sentence and the page; the loader refuses a number its sentence does not have.
-- The NSO monthly report (approved in week 1) now also gives retail sales and freight; it needs no new dataset.
--
-- Growth is stored as published, in an indicator of its own (*_GROWTH). It must not be calculated from two published
-- values: NSO revised its 2025 base (938.0 against 767.8 is +22%, NSO says +17.3%), and what counts as port cargo changed.
-- All new datasets are PENDING_REVIEW: read the terms, then catalog.approve_dataset(...).
-- =====================================================================
\set ON_ERROR_STOP 1
BEGIN;

INSERT INTO ref.units (unit_code, name_vi, quantity_kind) VALUES ('INDEX_POINT', 'Điểm chỉ số', 'index')
ON CONFLICT (unit_code) DO NOTHING;
UPDATE ref.indicators SET default_unit_code = 'INDEX_POINT',
       definition = 'UNCTAD liner shipping connectivity index, highest value of 2004 = 100; the series ends in 2021'
WHERE indicator_code = 'LINER_CONNECTIVITY';

INSERT INTO ref.indicators (indicator_code, name_vi, default_unit_code, is_additive, topic, sector_codes, definition,
                            external_codes) VALUES
 ('PORT_CARGO_GROWTH', 'Tăng trưởng hàng hóa qua cảng biển', 'PCT', false, 'maritime', '{MARITIME}',
  'Growth on the same period a year earlier, as published', '{}'),
 ('PORT_CONTAINER_GROWTH', 'Tăng trưởng container qua cảng', 'PCT', false, 'maritime', '{MARITIME}',
  'Growth on the same period a year earlier, as published', '{}'),
 ('ALL_PORTS_CARGO_TONNES', 'Hàng hóa qua cảng biển và cảng thủy nội địa', 'TONNE', true, 'maritime', '{MARITIME}',
  'Seaports and inland waterway ports together', '{}'),
 ('ALL_PORTS_CARGO_GROWTH', 'Tăng trưởng hàng hóa qua cảng biển và cảng thủy nội địa', 'PCT', false, 'maritime',
  '{MARITIME}', 'Growth on the same period a year earlier, as published', '{}'),
 ('INLAND_PORT_CARGO_TONNES', 'Hàng hóa qua cảng thủy nội địa', 'TONNE', true, 'maritime', '{MARITIME}',
  'Without the ports that provincial Departments of Construction manage', '{}'),
 ('INLAND_PORT_CARGO_GROWTH', 'Tăng trưởng hàng hóa qua cảng thủy nội địa', 'PCT', false, 'maritime', '{MARITIME}',
  'Growth on the same period a year earlier, as published', '{}'),
 ('FREIGHT_TONNES', 'Khối lượng hàng hóa vận chuyển', 'TONNE', true, 'transport', '{MARITIME}',
  'All modes of transport, NSO', '{}'),
 ('RETAIL_SERVICES_REVENUE', 'Tổng mức bán lẻ hàng hóa và doanh thu dịch vụ tiêu dùng', 'VND_BN', true, 'retail',
  '{ECOMMERCE,FNB}', 'Current prices, NSO', '{}'),
 ('RETAIL_SERVICES_GROWTH', 'Tăng trưởng tổng mức bán lẻ hàng hóa và doanh thu dịch vụ tiêu dùng', 'PCT', false, 'retail',
  '{ECOMMERCE,FNB}', 'Current prices, on the same period a year earlier, as published', '{}'),
 ('RETAIL_GOODS_REVENUE', 'Doanh thu bán lẻ hàng hóa', 'VND_BN', true, 'retail', '{ECOMMERCE}', 'Current prices, NSO', '{}'),
 ('RETAIL_GOODS_GROWTH', 'Tăng trưởng doanh thu bán lẻ hàng hóa', 'PCT', false, 'retail', '{ECOMMERCE}',
  'Current prices, on the same period a year earlier, as published', '{}'),
 ('LODGING_FOOD_REVENUE', 'Doanh thu dịch vụ lưu trú, ăn uống', 'VND_BN', true, 'fnb', '{FNB}',
  'Current prices, NSO. Accommodation is included: larger than the food and beverage service alone', '{}'),
 ('LODGING_FOOD_GROWTH', 'Tăng trưởng doanh thu dịch vụ lưu trú, ăn uống', 'PCT', false, 'fnb', '{FNB}',
  'Current prices, on the same period a year earlier, as published', '{}'),
 ('ECOM_B2C_REVENUE', 'Doanh thu thương mại điện tử bán lẻ (B2C)', 'USD', true, 'ecommerce', '{ECOMMERCE}',
  'Goods and services sold online to consumers, Ministry of Industry and Trade; not the sales of the four platforms', '{}'),
 ('ECOM_B2C_GROWTH', 'Tăng trưởng doanh thu thương mại điện tử bán lẻ (B2C)', 'PCT', false, 'ecommerce', '{ECOMMERCE}',
  'On the same period a year earlier, as published', '{}'),
 ('ECOM_B2C_SHARE', 'Tỷ trọng thương mại điện tử bán lẻ trong tổng mức bán lẻ', 'PCT', false, 'ecommerce', '{ECOMMERCE}',
  'As published by the Ministry of Industry and Trade', '{}'),
 ('INTERNET_USERS_PCT', 'Tỷ lệ người dùng Internet', 'PCT', false, 'ecommerce', '{ECOMMERCE}',
  'Individuals using the Internet, % of population (WDI)', '{"WB":"IT.NET.USER.ZS"}')
ON CONFLICT (indicator_code) DO NOTHING;

INSERT INTO catalog.data_sources (source_code, name, publisher, publisher_type, homepage_url, country_code,
                                  default_authority_score) VALUES
 ('VN_VIMAWA', 'Vietnam Maritime and Waterways Administration', 'Cục Hàng hải và Đường thủy Việt Nam', 'government',
  'https://vinamarine.gov.vn', 'VN', 0.95),
 ('VN_VPA', 'Vietnam Seaports Association', 'Hiệp hội Cảng biển Việt Nam', 'industry_body', 'https://www.vpa.org.vn', 'VN', 0.75),
 ('VN_MOIT', 'Ministry of Industry and Trade', 'Bộ Công Thương', 'government', 'https://moit.gov.vn', 'VN', 0.90)
ON CONFLICT (source_code) DO NOTHING;

CREATE TEMP TABLE _new ON COMMIT DROP AS SELECT * FROM (VALUES
 ('WORLDBANK', 'WB_WDI_SECTORS', 'World Bank WDI: ports and internet use, six ASEAN countries',
  'Container port traffic, liner shipping connectivity (until 2021) and internet users; annual.',
  'api', 'https://api.worldbank.org/v2/country/VNM/indicator/IS.SHP.GOOD.TU?format=json', 'annual', '0 6 1 * *', 'CC-BY-4.0',
  ARRAY['api.worldbank.org'], 'CC BY 4.0 with attribution.', 'mi.connectors.worldbank:IndicatorConnector',
  '{"country":"VNM;THA;MYS;SGP;IDN;PHL","start_year":2015,"indicators":["IS.SHP.GOOD.TU","IS.SHP.GCNW.XQ","IT.NET.USER.ZS"]}'),
 ('VN_VIMAWA', 'VN_PORT_FIGURES', 'Port cargo and containers, national totals',
  'Totals the administration gives at year end and each month, mostly estimates. What is counted changes between statements.',
  'manual_upload', NULL, 'irregular', NULL, NULL, '{}'::text[],
  'Short facts with their page as source; quotes under 200 characters (VERIFY the terms of each page).',
  'mi.connectors.figures:ReviewedFiguresConnector', '{}'),
 ('VN_VPA', 'VN_VPA_CONTAINER_FIGURES', 'Containers at the ports in the statistics of the Seaports Association',
  'Monthly TEU of the ports in the table of the association: fewer ports than the national total.',
  'manual_upload', NULL, 'irregular', NULL, NULL, '{}'::text[],
  'Short facts with their page as source; quotes under 200 characters (VERIFY the terms of the page).',
  'mi.connectors.figures:ReviewedFiguresConnector', '{}'),
 ('VN_MOIT', 'VN_ECOMMERCE_FIGURES', 'Retail e-commerce, national totals',
  'Revenue, growth and share of retail that the ministry gives in its white books and statements; mostly rounded estimates.',
  'manual_upload', NULL, 'irregular', NULL, NULL, '{}'::text[],
  'Short facts with their page as source; quotes under 200 characters (VERIFY the terms of each page).',
  'mi.connectors.figures:ReviewedFiguresConnector', '{}'),
 ('VN_NSO', 'VN_NSO_RETAIL_FIGURES', 'Retail and consumer services by group',
  'Goods, and accommodation and food services: parts of the total that the text of the monthly report leaves out.',
  'manual_upload', NULL, 'irregular', NULL, 'NSO-cite-source', '{}'::text[],
  'Government statistics; cite the source.', 'mi.connectors.figures:ReviewedFiguresConnector', '{}')
) AS v(source_code, dataset_code, name, description, access_method, endpoint, frequency, schedule_cron, license_code,
       domains, basis, connector, config);

INSERT INTO catalog.source_datasets
  (source_id, dataset_code, name, description, access_method, endpoint, frequency, schedule_cron, license_id,
   content_retention)
SELECT s.source_id, n.dataset_code, n.name, n.description, n.access_method::catalog.access_method, n.endpoint,
       n.frequency, n.schedule_cron, l.license_id, 'full_text'
FROM _new n JOIN catalog.data_sources s USING (source_code) LEFT JOIN catalog.licenses l ON l.code = n.license_code
ON CONFLICT (dataset_code) DO NOTHING;

INSERT INTO catalog.dataset_rights
  (dataset_id, may_access, may_store_raw, may_transform, may_embed, may_quote, excerpt_max_chars,
   may_commercial_use, may_redistribute, attribution_required, cite_only, basis)
SELECT d.dataset_id, true, true, true, false, true, 300, NULL, false, true, false, n.basis
FROM _new n JOIN catalog.source_datasets d USING (dataset_code)
ON CONFLICT (dataset_id) DO NOTHING;

INSERT INTO catalog.access_policies (dataset_id, allow_domains, min_interval_s, daily_quota)
SELECT d.dataset_id, n.domains, 1, 100 FROM _new n JOIN catalog.source_datasets d USING (dataset_code)
ON CONFLICT (dataset_id) DO NOTHING;

INSERT INTO catalog.connector_configs (dataset_id, connector_class, config)
SELECT d.dataset_id, n.connector, n.config::jsonb FROM _new n JOIN catalog.source_datasets d USING (dataset_code)
ON CONFLICT (dataset_id) DO NOTHING;

INSERT INTO catalog.dq_rules (dataset_id, check_code, severity, params, description)
SELECT d.dataset_id, 'value_non_negative', 'fail', '{"except_units":["PCT"]}', 'No negative values, except growth'
FROM _new n JOIN catalog.source_datasets d USING (dataset_code)
ON CONFLICT DO NOTHING;

COMMIT;

SELECT dataset_code, license_status FROM catalog.source_datasets
WHERE dataset_code IN ('WB_WDI_SECTORS', 'VN_PORT_FIGURES', 'VN_VPA_CONTAINER_FIGURES', 'VN_ECOMMERCE_FIGURES',
                       'VN_NSO_RETAIL_FIGURES') ORDER BY 1;
