-- =====================================================================
-- 0022: Figures of three data companies: sales on the e-commerce platforms, and food service.
-- Draft by Claude, 2026-12-31. Runs after 0021. Safe to run more than once, and safe on a database that has data.
--
-- Metric and YouNet ECI both estimate the sales of Shopee, TikTok Shop, Lazada and Tiki, and differ: Metric has 429.7
-- thousand billion VND for 2025, YouNet ECI 458.16. Each is a dataset of its own, so that no answer mixes them. Neither is
-- the B2C revenue of the Ministry of Industry and Trade (VN_ECOMMERCE_FIGURES), which counts more than four platforms.
-- iPOS estimates food service alone; LODGING_FOOD_REVENUE of NSO also has accommodation.
-- All new datasets are PENDING_REVIEW: read the terms, then catalog.approve_dataset(...).
-- =====================================================================
\set ON_ERROR_STOP 1
BEGIN;

INSERT INTO ref.indicators (indicator_code, name_vi, default_unit_code, is_additive, topic, sector_codes, definition,
                            external_codes) VALUES
 ('ECOM_PLATFORM_GROWTH', 'Tăng trưởng doanh số trên sàn TMĐT', 'PCT', false, 'ecommerce', '{ECOMMERCE}',
  'Shopee, TikTok Shop, Lazada and Tiki together; on the same period a year earlier, as published', '{}'),
 ('FNB_REVENUE_GROWTH', 'Tăng trưởng doanh thu dịch vụ ăn uống', 'PCT', false, 'fnb', '{FNB}',
  'On the same period a year earlier, as published', '{}')
ON CONFLICT (indicator_code) DO NOTHING;

INSERT INTO catalog.data_sources (source_code, name, publisher, publisher_type, homepage_url, country_code,
                                  default_authority_score) VALUES
 ('VN_METRIC', 'Metric.vn', 'Metric', 'commercial', 'https://metric.vn', 'VN', 0.60),
 ('VN_YOUNET', 'YouNet ECI', 'YouNet ECI', 'commercial', NULL, 'VN', 0.60),
 ('VN_IPOS', 'iPOS.vn', 'iPOS.vn', 'commercial', 'https://ipos.vn', 'VN', 0.60)
ON CONFLICT (source_code) DO NOTHING;

CREATE TEMP TABLE _new ON COMMIT DROP AS SELECT * FROM (VALUES
 ('VN_METRIC', 'VN_METRIC_ECOM_FIGURES', 'Sales on four e-commerce platforms, Metric',
  'Sales, units and shops with orders on Shopee, TikTok Shop, Lazada and Tiki: quarters and year to date, estimates.'),
 ('VN_YOUNET', 'VN_YOUNET_ECOM_FIGURES', 'Sales on four e-commerce platforms, YouNet ECI',
  'GMV, units and shops with sales on the same four platforms, by another method: do not mix with Metric.'),
 ('VN_IPOS', 'VN_IPOS_FNB_FIGURES', 'Food service revenue and outlets, iPOS.vn',
  'Yearly and half-year estimates from the survey of iPOS.vn and Nestlé Professional.')
) AS v(source_code, dataset_code, name, description);

INSERT INTO catalog.source_datasets
  (source_id, dataset_code, name, description, access_method, frequency, content_retention)
SELECT s.source_id, n.dataset_code, n.name, n.description, 'manual_upload', 'irregular', 'full_text'
FROM _new n JOIN catalog.data_sources s USING (source_code)
ON CONFLICT (dataset_code) DO NOTHING;

INSERT INTO catalog.dataset_rights
  (dataset_id, may_access, may_store_raw, may_transform, may_embed, may_quote, excerpt_max_chars,
   may_commercial_use, may_redistribute, attribution_required, cite_only, basis)
SELECT d.dataset_id, true, true, true, false, true, 300, NULL, false, true, false,
       'Short facts the press reports, with the page as source; quotes under 200 characters. The full reports are not used (VERIFY).'
FROM _new n JOIN catalog.source_datasets d USING (dataset_code)
ON CONFLICT (dataset_id) DO NOTHING;

INSERT INTO catalog.access_policies (dataset_id, allow_domains, min_interval_s, daily_quota)
SELECT d.dataset_id, '{}'::text[], 1, 100 FROM _new n JOIN catalog.source_datasets d USING (dataset_code)
ON CONFLICT (dataset_id) DO NOTHING;

INSERT INTO catalog.connector_configs (dataset_id, connector_class, config)
SELECT d.dataset_id, 'mi.connectors.figures:ReviewedFiguresConnector', '{}'
FROM _new n JOIN catalog.source_datasets d USING (dataset_code)
ON CONFLICT (dataset_id) DO NOTHING;

INSERT INTO catalog.dq_rules (dataset_id, check_code, severity, params, description)
SELECT d.dataset_id, 'value_non_negative', 'fail', '{"except_units":["PCT"]}', 'No negative values, except growth'
FROM _new n JOIN catalog.source_datasets d USING (dataset_code)
ON CONFLICT DO NOTHING;

COMMIT;

SELECT dataset_code, license_status FROM catalog.source_datasets
WHERE dataset_code IN ('VN_METRIC_ECOM_FIGURES', 'VN_YOUNET_ECOM_FIGURES', 'VN_IPOS_FNB_FIGURES') ORDER BY 1;
