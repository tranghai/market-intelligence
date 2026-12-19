-- =====================================================================
-- Reference rows the Viet Nam export baseline needs. Draft by Claude, 2026-12-19.
-- Runs after the database build; safe to run again (ON CONFLICT DO NOTHING).
-- Called by db/load_vn_export_baseline.ps1 and .sh before load.sql.
--
-- Adds:
--   * 2 sources and 3 datasets, all PENDING_REVIEW with proposed rights:
--       VN_MOIT_XNK_ANNUAL_REPORT  Bo Cong Thuong annual import-export report
--       VN_NSO_TRADE_ANNUAL        Cuc Thong ke annual trade overview
--       MI_VN_EXPORT_BASELINE      our own compiled file (holds the raw asset)
--   * 7 more Customs commodity groups (VN_CUSTOMS_GOODS)
--   * 10 more HS2022 headings, including TOTAL for all goods
--   * 5 more markets (HKG, CAN, AUS, TWN, THA)
-- =====================================================================
\set ON_ERROR_STOP 1
BEGIN;

INSERT INTO catalog.data_sources (source_code, name, publisher, publisher_type, homepage_url, country_code, default_authority_score) VALUES
 ('VN_MOIT',     'Ministry of Industry and Trade', 'Bo Cong Thuong', 'government', 'https://moit.gov.vn', 'VN', 0.90),
 ('MI_RESEARCH', 'Market Intelligence team compilations', 'Market Intelligence project', 'tenant', NULL, 'VN', 0.50)
ON CONFLICT (source_code) DO NOTHING;

INSERT INTO catalog.source_datasets
  (source_id, dataset_code, name, description, access_method, endpoint, frequency,
   license_id, content_retention, release_lag_days, freshness_sla_days)
SELECT s.source_id, v.dataset_code, v.name, v.description, 'manual_upload'::catalog.access_method,
       v.endpoint, v.frequency,
       (SELECT license_id FROM catalog.licenses WHERE code = v.license_code),
       'full_text'::catalog.content_retention, v.lag, v.sla
FROM (VALUES
 ('VN_MOIT','VN_MOIT_XNK_ANNUAL_REPORT','MOIT annual Viet Nam import-export report: market tables',
  'Bao cao Xuat nhap khau Viet Nam (yearly book). Market tables by product, mostly from Customs data. Figures only.',
  'https://trungtamwto.vn','annual', NULL, 150, 400),
 ('VN_NSO','VN_NSO_TRADE_ANNUAL','NSO annual trade overview article',
  'Year-end overview of goods trade (preliminary totals and main markets, rounded).',
  'https://www.nso.gov.vn','annual','NSO-cite-source', 7, 400),
 ('MI_RESEARCH','MI_VN_EXPORT_BASELINE','Viet Nam exports 2022-2025: compiled baseline file',
  'vn_export_long.csv compiled on 2026-12-19 from Customs, MOIT, NSO and UN Comtrade. Each row keeps its own source; this dataset only holds the file as the raw asset.',
  NULL,'once', NULL, NULL, NULL)
) AS v(source_code, dataset_code, name, description, endpoint, frequency, license_code, lag, sla)
JOIN catalog.data_sources s ON s.source_code = v.source_code
ON CONFLICT (dataset_code) DO NOTHING;

INSERT INTO catalog.dataset_rights
  (dataset_id, may_access, may_store_raw, may_transform, may_embed, may_quote, excerpt_max_chars,
   may_commercial_use, may_redistribute, attribution_required, cite_only, basis)
SELECT d.dataset_id, true, true, true, false, true, 300, NULL, false, true, v.cite_only, v.basis
FROM (VALUES
 ('VN_MOIT_XNK_ANNUAL_REPORT', true,  'Published government report; store the figures and the table locator only.'),
 ('VN_NSO_TRADE_ANNUAL',       true,  'Government statistics; cite source.'),
 ('MI_VN_EXPORT_BASELINE',     false, 'Our own compilation; each row keeps the rights of its original dataset.')
) AS v(dataset_code, cite_only, basis)
JOIN catalog.source_datasets d ON d.dataset_code = v.dataset_code
ON CONFLICT (dataset_id) DO NOTHING;

INSERT INTO catalog.dataset_indicator_map
  (dataset_id, indicator_id, source_series_code, definition_note, basis, comparability_group, expected_gap_note)
SELECT d.dataset_id, i.indicator_id, NULL, v.definition, v.basis, v.grp, v.gap
FROM (VALUES
 ('VN_MOIT_XNK_ANNUAL_REPORT','Exports by market and product as printed in the MOIT yearbook (stored in obs.trade_flows)',
   'FOB, USD, printed in million USD with one decimal','VN_CUSTOMS_BASIS',
   'Built from Customs data but may use earlier figures; small gaps to the official Customs table are expected'),
 ('VN_NSO_TRADE_ANNUAL','Year-end preliminary totals by main market (stored in obs.trade_flows)',
   'FOB, USD, rounded to 0.1 billion','VN_CUSTOMS_BASIS','Preliminary and rounded')
) AS v(dataset_code, definition, basis, grp, gap)
JOIN catalog.source_datasets d ON d.dataset_code = v.dataset_code
JOIN ref.indicators i ON i.indicator_code = 'EXPORT_VALUE'
ON CONFLICT DO NOTHING;

INSERT INTO ref.classification_codes (system_code, code, name_vi, level) VALUES
 ('VN_CUSTOMS_GOODS','MACHINERY','Máy móc, thiết bị, dụng cụ phụ tùng khác',1),
 ('VN_CUSTOMS_GOODS','FOOTWEAR','Giày dép các loại',1),
 ('VN_CUSTOMS_GOODS','WOOD','Gỗ và sản phẩm gỗ',1),
 ('VN_CUSTOMS_GOODS','CASHEW','Hạt điều',1),
 ('VN_CUSTOMS_GOODS','RICE','Gạo',1),
 ('VN_CUSTOMS_GOODS','PEPPER','Hạt tiêu',1),
 ('VN_CUSTOMS_GOODS','FRUIT_VEG','Hàng rau quả',1)
ON CONFLICT (system_code, code) DO NOTHING;

INSERT INTO ref.classification_codes (system_code, code, name_vi, name_en, level) VALUES
 ('HS2022','TOTAL','Tất cả hàng hóa','All commodities',0),
 ('HS2022','07','Rau','Edible vegetables',1),
 ('HS2022','08','Quả và hạt ăn được','Edible fruit and nuts',1),
 ('HS2022','080132','Hạt điều đã bóc vỏ','Cashew nuts, shelled',3),
 ('HS2022','0904','Hạt tiêu, ớt khô','Pepper; dried capsicum',2),
 ('HS2022','1006','Gạo','Rice',2),
 ('HS2022','44','Gỗ và sản phẩm gỗ','Wood and articles of wood',1),
 ('HS2022','64','Giày dép','Footwear',1),
 ('HS2022','84','Máy móc, thiết bị cơ khí','Machinery and mechanical appliances',1),
 ('HS2022','9403','Đồ nội thất khác','Other furniture',2)
ON CONFLICT (system_code, code) DO NOTHING;

-- Approximate group -> HS map for the new groups (VERIFY against Customs' own notes)
INSERT INTO ref.classification_crosswalk (from_class_id, to_class_id, relation)
SELECT a.class_id, b.class_id, 'n:m'
FROM (VALUES ('MACHINERY','84'), ('FOOTWEAR','64'), ('WOOD','44'), ('WOOD','9403'),
             ('CASHEW','080132'), ('RICE','1006'), ('PEPPER','0904'), ('FRUIT_VEG','07'), ('FRUIT_VEG','08')
) AS m(group_code, hs_code)
JOIN ref.classification_codes a ON a.system_code = 'VN_CUSTOMS_GOODS' AND a.code = m.group_code
JOIN ref.classification_codes b ON b.system_code = 'HS2022' AND b.code = m.hs_code
ON CONFLICT DO NOTHING;

INSERT INTO ref.geographies (code_system, code, name_vi, name_en, admin_level, valid_from)
SELECT 'ISO3166', v.code, v.name_vi, v.name_en, 0, '2000-01-01'
FROM (VALUES
 ('HKG','Hồng Kông (Trung Quốc)','Hong Kong, China'), ('CAN','Canada','Canada'),
 ('AUS','Ôxtrâylia','Australia'), ('TWN','Đài Loan (Trung Quốc)','Taiwan, China'), ('THA','Thái Lan','Thailand')
) AS v(code, name_vi, name_en)
ON CONFLICT DO NOTHING;

COMMIT;
