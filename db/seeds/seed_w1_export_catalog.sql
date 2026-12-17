-- =====================================================================
-- Week 1 (export) source registry. Draft by Claude, 2026-12-17.
-- Runs after migration 0004.
--
-- Every dataset starts as PENDING_REVIEW with a proposed rights row. A person
-- reads each source's terms and calls catalog.approve_dataset(...); until then
-- catalog.can_fetch() is false and connectors must not run.
-- Items marked VERIFY are my assumptions to check in week 0: release lags,
-- endpoints, agency names after the 2025 changes, and the HS mapping.
-- =====================================================================

-- Sources ---------------------------------------------------------------
INSERT INTO catalog.data_sources (source_code, name, publisher, publisher_type, homepage_url, country_code, default_authority_score) VALUES
 ('VN_CUSTOMS', 'Vietnam Customs statistics', 'Cuc Hai quan (VERIFY current name)', 'government', 'https://www.customs.gov.vn', 'VN', 0.95),
 ('VN_NSO',     'National Statistics Office',  'Cuc Thong ke (VERIFY current name)', 'government', 'https://www.nso.gov.vn',     'VN', 0.95),
 ('UNCOMTRADE', 'UN Comtrade',                 'United Nations Statistics Division', 'intergovernmental', 'https://comtradeplus.un.org', NULL, 0.90),
 ('WORLDBANK',  'World Bank Open Data',        'World Bank',                         'intergovernmental', 'https://data.worldbank.org',  NULL, 0.90),
 ('VN_LEGAL_DB','National legal document database', 'Bo Tu phap (VERIFY)',           'government', 'https://vbpl.vn',            'VN', 0.95)
ON CONFLICT (source_code) DO NOTHING;

-- Datasets --------------------------------------------------------------
INSERT INTO catalog.source_datasets
  (source_id, dataset_code, name, description, access_method, endpoint, frequency, schedule_cron,
   license_id, content_retention, release_lag_days, freshness_sla_days, release_calendar_url)
SELECT s.source_id, v.dataset_code, v.name, v.description, v.access_method::catalog.access_method,
       v.endpoint, v.frequency, v.schedule_cron,
       (SELECT license_id FROM catalog.licenses WHERE code = v.license_code),
       v.retention::catalog.content_retention, v.lag, v.sla, v.calendar
FROM (VALUES
 ('VN_CUSTOMS','VN_CUSTOMS_TRADE_MONTHLY','Customs monthly exports and imports by main commodity group',
  'Official monthly figures; FOB exports, CIF imports; by commodity group and by market. Revises earlier months.',
  'file','https://www.customs.gov.vn (statistics section, VERIFY path)','monthly','0 7 * * *',
  NULL,'full_text', 15, 45, NULL),
 ('VN_CUSTOMS','VN_CUSTOMS_TRADE_HALFMONTH','Customs half-month preliminary trade',
  'Preliminary figures for each half month; stored as is_preliminary releases with frequency H.',
  'file','https://www.customs.gov.vn (statistics section, VERIFY path)','monthly','0 7 * * *',
  NULL,'full_text', 5, 20, NULL),
 ('VN_NSO','VN_NSO_SOCIOECON_MONTHLY','NSO monthly socio-economic report: trade section',
  'Early national estimate of the month''s exports and imports, published before Customs final figures.',
  'file','https://www.nso.gov.vn (monthly report, VERIFY path)','monthly','0 8 * * *',
  'NSO-cite-source','full_text', 6, 40, NULL),
 ('UNCOMTRADE','UNCOMTRADE_VN_REPORTED','UN Comtrade: trade reported by Viet Nam (HS)',
  'Viet Nam as reporter; HS detail for the pilot headings only; preview API capped at 500 records per call.',
  'api','https://comtradeapi.un.org/public/v1/preview/C/M/HS','monthly','0 9 * * 1',
  NULL,'full_text', 60, 120, NULL),
 ('UNCOMTRADE','UNCOMTRADE_PARTNER_MIRROR','UN Comtrade: partners'' imports from Viet Nam (mirror)',
  'Partner countries as reporter, Viet Nam as partner; usually CIF and on partner timing.',
  'api','https://comtradeapi.un.org/public/v1/preview/C/M/HS','monthly','0 9 * * 1',
  NULL,'full_text', 90, 150, NULL),
 ('WORLDBANK','WB_WDI_TRADE_VN','World Bank WDI: Viet Nam merchandise trade',
  'Annual merchandise exports and imports, current USD.',
  'api','https://api.worldbank.org/v2/country/VNM/indicator/TX.VAL.MRCH.CD.WT?format=json','annual','0 6 1 * *',
  'CC-BY-4.0','full_text', 180, 400, NULL),
 ('VN_LEGAL_DB','VN_LEGAL_FTA_TEXTS','Free trade agreements and implementing decrees',
  'Texts of FTAs Viet Nam has signed and the decrees on preferential tariffs; used for regulation claims.',
  'manual_upload', NULL,'irregular', NULL,
  NULL,'full_text', NULL, 120, NULL)   -- check for new tariff decrees at least every 120 days
) AS v(source_code, dataset_code, name, description, access_method, endpoint, frequency, schedule_cron,
       license_code, retention, lag, sla, calendar)
JOIN catalog.data_sources s ON s.source_code = v.source_code
ON CONFLICT (dataset_code) DO NOTHING;

-- Proposed rights (reviewed_at stays NULL until a person approves) --------
INSERT INTO catalog.dataset_rights
  (dataset_id, may_access, may_store_raw, may_transform, may_embed, may_quote, excerpt_max_chars,
   may_commercial_use, may_redistribute, attribution_required, cite_only, basis)
SELECT d.dataset_id, true, true, true, v.may_embed, true, v.excerpt, v.commercial, v.redistribute, true, false, v.basis
FROM (VALUES
 ('VN_CUSTOMS_TRADE_MONTHLY',  true, 300, NULL::boolean, false, 'Government statistics; cite source. Read the site terms in week 0.'),
 ('VN_CUSTOMS_TRADE_HALFMONTH',true, 300, NULL,          false, 'Government statistics; cite source. Read the site terms in week 0.'),
 ('VN_NSO_SOCIOECON_MONTHLY',  true, 300, NULL,          false, 'Government statistics; cite source. Read the site terms in week 0.'),
 ('UNCOMTRADE_VN_REPORTED',    false,300, NULL,          false, 'UN Comtrade terms of use; tables only, no embedding needed; no redistribution of bulk data.'),
 ('UNCOMTRADE_PARTNER_MIRROR', false,300, NULL,          false, 'UN Comtrade terms of use; tables only, no embedding needed; no redistribution of bulk data.'),
 ('WB_WDI_TRADE_VN',           false,300, true,          true,  'CC BY 4.0 with attribution.'),
 ('VN_LEGAL_FTA_TEXTS',        true, 1000,true,          true,  'Legal documents are excluded from copyright under the IP law (VERIFY with counsel).')
) AS v(dataset_code, may_embed, excerpt, commercial, redistribute, basis)
JOIN catalog.source_datasets d ON d.dataset_code = v.dataset_code
ON CONFLICT (dataset_id) DO NOTHING;

-- Access policies (polite fetching) ---------------------------------------
INSERT INTO catalog.access_policies (dataset_id, allow_domains, min_interval_s, daily_quota)
SELECT d.dataset_id, v.domains, v.interval_s, v.quota
FROM (VALUES
 ('VN_CUSTOMS_TRADE_MONTHLY',  ARRAY['www.customs.gov.vn','customs.gov.vn'], 10.0, 200),
 ('VN_CUSTOMS_TRADE_HALFMONTH',ARRAY['www.customs.gov.vn','customs.gov.vn'], 10.0, 200),
 ('VN_NSO_SOCIOECON_MONTHLY',  ARRAY['www.nso.gov.vn','nso.gov.vn'],         10.0, 200),
 ('UNCOMTRADE_VN_REPORTED',    ARRAY['comtradeapi.un.org'],                   2.0, 400),
 ('UNCOMTRADE_PARTNER_MIRROR', ARRAY['comtradeapi.un.org'],                   2.0, 400),
 ('WB_WDI_TRADE_VN',           ARRAY['api.worldbank.org'],                    1.0, 1000)
) AS v(dataset_code, domains, interval_s, quota)
JOIN catalog.source_datasets d ON d.dataset_code = v.dataset_code
ON CONFLICT (dataset_id) DO NOTHING;

-- Connector configs (class names are the planned Python modules, not built yet)
INSERT INTO catalog.connector_configs (dataset_id, connector_class, config)
SELECT d.dataset_id, v.cls, v.cfg::jsonb
FROM (VALUES
 ('VN_CUSTOMS_TRADE_MONTHLY',  'mi.connectors.customs:CustomsWorkbookConnector', '{"refetch_periods":3,"sheets":["export_by_group","export_by_market"]}'),
 ('VN_CUSTOMS_TRADE_HALFMONTH','mi.connectors.customs:CustomsWorkbookConnector', '{"refetch_periods":2,"preliminary":true}'),
 ('VN_NSO_SOCIOECON_MONTHLY',  'mi.connectors.nso:MonthlyReportConnector',       '{"refetch_periods":2,"section":"trade"}'),
 ('UNCOMTRADE_VN_REPORTED',    'mi.connectors.comtrade:PreviewConnector',        '{"reporterCode":"704","flowCode":"X","cmdCode":["0901","2101","8517","8471","8542","0306","6109","6203"],"max_records":500}'),
 ('UNCOMTRADE_PARTNER_MIRROR', 'mi.connectors.comtrade:PreviewConnector',        '{"partnerCode":"704","flowCode":"M","cmdCode":["0901","2101"],"reporters":["842","276","380","724","392"],"max_records":500}'),
 ('WB_WDI_TRADE_VN',           'mi.connectors.worldbank:IndicatorConnector',     '{"country":"VNM","indicators":["TX.VAL.MRCH.CD.WT","TM.VAL.MRCH.CD.WT"]}')
) AS v(dataset_code, cls, cfg)
JOIN catalog.source_datasets d ON d.dataset_code = v.dataset_code
ON CONFLICT (dataset_id) DO NOTHING;

-- Data contract for the Customs workbook ----------------------------------
INSERT INTO catalog.dataset_fields (dataset_id, field_name, data_type, unit_code, is_required, description)
SELECT d.dataset_id, f.field_name, f.data_type, f.unit_code, f.is_required, f.description
FROM catalog.source_datasets d
CROSS JOIN (VALUES
 ('period',          'text',    NULL,    true,  'Month or half month as printed, e.g. 11/2026 or 1-15/11/2026'),
 ('commodity_group', 'text',    NULL,    true,  'Main commodity group name as printed; mapped to VN_CUSTOMS_GOODS'),
 ('partner',         'text',    NULL,    false, 'Market name when the sheet is by market'),
 ('quantity',        'numeric', 'TONNE', false, 'Only for groups reported in tonnes, e.g. coffee'),
 ('value_usd',       'numeric', 'USD',   true,  'Exports FOB, imports CIF'),
 ('fdi_flag',        'text',    NULL,    false, 'FDI vs domestic sector split when given')
) AS f(field_name, data_type, unit_code, is_required, description)
WHERE d.dataset_code IN ('VN_CUSTOMS_TRADE_MONTHLY','VN_CUSTOMS_TRADE_HALFMONTH')
ON CONFLICT DO NOTHING;

-- Reference data the export brief needs ------------------------------------
INSERT INTO ref.indicators (indicator_code, name_vi, name_en, default_unit_code, is_additive, topic, sector_codes, external_codes) VALUES
 ('EXPORT_QUANTITY','Luong hang xuat khau','Export quantity','TONNE',true,'trade','{EXPORT}','{}'),
 ('MERCH_EXPORT_VALUE_WDI','Xuat khau hang hoa (WDI)','Merchandise exports, current USD (WDI)','USD',true,'trade','{EXPORT}','{"WB":"TX.VAL.MRCH.CD.WT"}'),
 ('MERCH_IMPORT_VALUE_WDI','Nhap khau hang hoa (WDI)','Merchandise imports, current USD (WDI)','USD',true,'trade','{EXPORT}','{"WB":"TM.VAL.MRCH.CD.WT"}')
ON CONFLICT (indicator_code) DO NOTHING;

-- World aggregate and main partner markets (validity before 2000 not modelled)
INSERT INTO ref.geographies (code_system, code, name_vi, name_en, admin_level, valid_from)
VALUES ('MI_AGG','WLD','The gioi','World',0,'1900-01-01')
ON CONFLICT DO NOTHING;
INSERT INTO ref.geographies (code_system, code, name_vi, name_en, admin_level, valid_from)
SELECT 'ISO3166', v.code, v.name_vi, v.name_en, 0, '2000-01-01'
FROM (VALUES
 ('USA','Hoa Ky','United States'), ('CHN','Trung Quoc','China'), ('JPN','Nhat Ban','Japan'),
 ('KOR','Han Quoc','Korea, Rep.'), ('DEU','Duc','Germany'), ('ITA','Y','Italy'), ('ESP','Tay Ban Nha','Spain'),
 ('BEL','Bi','Belgium'), ('NLD','Ha Lan','Netherlands'), ('GBR','Anh','United Kingdom'),
 ('RUS','Nga','Russian Federation'), ('PHL','Philippines','Philippines'), ('DZA','Algeria','Algeria'), ('IND','An Do','India')
) AS v(code, name_vi, name_en)
ON CONFLICT DO NOTHING;

-- HS headings for the export groups and an approximate group -> HS map (VERIFY against Customs' own notes)
INSERT INTO ref.classification_codes (system_code, code, name_en, level) VALUES
 ('HS2022','03','Fish and crustaceans',1), ('HS2022','1604','Prepared fish',2), ('HS2022','1605','Prepared crustaceans and molluscs',2),
 ('HS2022','0306','Crustaceans',2),
 ('HS2022','8517','Telephone sets incl. smartphones',2),
 ('HS2022','8471','Computers',2), ('HS2022','8473','Parts of computers',2), ('HS2022','8542','Integrated circuits',2),
 ('HS2022','61','Knitted apparel',1), ('HS2022','62','Non-knitted apparel',1),
 ('HS2022','6109','T-shirts, knitted',2), ('HS2022','6203','Men''s suits and trousers',2)
ON CONFLICT (system_code, code) DO NOTHING;

INSERT INTO ref.classification_crosswalk (from_class_id, to_class_id, relation)
SELECT a.class_id, b.class_id, 'n:m'
FROM (VALUES
 ('SEAFOOD','03'), ('SEAFOOD','1604'), ('SEAFOOD','1605'),
 ('PHONES','8517'),
 ('ELECTRONICS','8471'), ('ELECTRONICS','8473'), ('ELECTRONICS','8542'),
 ('TEXTILES','61'), ('TEXTILES','62')
) AS m(group_code, hs_code)
JOIN ref.classification_codes a ON a.system_code = 'VN_CUSTOMS_GOODS' AND a.code = m.group_code
JOIN ref.classification_codes b ON b.system_code = 'HS2022' AND b.code = m.hs_code
ON CONFLICT DO NOTHING;

-- Which indicator each dataset reports, and what may be compared ---------------
INSERT INTO catalog.dataset_indicator_map
  (dataset_id, indicator_id, source_series_code, definition_note, basis, comparability_group, expected_gap_note)
SELECT d.dataset_id, i.indicator_id, v.series, v.definition, v.basis, v.grp, v.gap
FROM (VALUES
 ('VN_CUSTOMS_TRADE_MONTHLY','EXPORT_VALUE',NULL,'Goods exported, recorded on customs declarations','FOB, USD','VN_CUSTOMS_BASIS',
   'Later months revise earlier ones; half-month figures are preliminary'),
 ('VN_CUSTOMS_TRADE_MONTHLY','IMPORT_VALUE',NULL,'Goods imported, recorded on customs declarations','CIF, USD','VN_CUSTOMS_BASIS_M',NULL),
 ('VN_CUSTOMS_TRADE_MONTHLY','EXPORT_QUANTITY',NULL,'Quantity for groups reported in tonnes','Tonnes','VN_CUSTOMS_QTY',NULL),
 ('VN_CUSTOMS_TRADE_HALFMONTH','EXPORT_VALUE',NULL,'Preliminary exports for a half month','FOB, USD, preliminary','VN_CUSTOMS_BASIS',
   'Preliminary; sum of halves can differ from the official month'),
 ('VN_NSO_SOCIOECON_MONTHLY','EXPORT_VALUE',NULL,'Early estimate of the month''s exports','FOB, USD, estimate','VN_CUSTOMS_BASIS',
   'Estimate made before the month closes; expect a gap to Customs final'),
 ('VN_NSO_SOCIOECON_MONTHLY','IMPORT_VALUE',NULL,'Early estimate of the month''s imports','CIF, USD, estimate','VN_CUSTOMS_BASIS_M',NULL),
 ('UNCOMTRADE_VN_REPORTED','EXPORT_VALUE','X','Viet Nam-reported exports by HS heading (stored in obs.trade_flows)','FOB, USD, HS detail','VN_CUSTOMS_BASIS',
   'HS detail only for the headings pulled; not a national total'),
 ('UNCOMTRADE_PARTNER_MIRROR','EXPORT_VALUE','M (partner)','Partners'' imports from Viet Nam (stored in obs.trade_flows)','CIF, USD, partner timing','PARTNER_MIRROR_CIF',
   'Mirror data differs by freight and insurance, timing, re-exports and partner attribution; a gap is expected, not a contradiction'),
 ('WB_WDI_TRADE_VN','MERCH_EXPORT_VALUE_WDI','TX.VAL.MRCH.CD.WT','Merchandise exports, WTO-based compilation','Current USD, annual','WDI_MERCH',
   'Annual and compiled by WTO and World Bank; compare to Customs only at annual level'),
 ('WB_WDI_TRADE_VN','MERCH_IMPORT_VALUE_WDI','TM.VAL.MRCH.CD.WT','Merchandise imports, WTO-based compilation','Current USD, annual','WDI_MERCH_M',NULL)
) AS v(dataset_code, indicator_code, series, definition, basis, grp, gap)
JOIN catalog.source_datasets d ON d.dataset_code = v.dataset_code
JOIN ref.indicators i ON i.indicator_code = v.indicator_code
ON CONFLICT DO NOTHING;

-- Dataset-specific quality rules (global rules come from migration 0003) ------
INSERT INTO catalog.dq_rules (dataset_id, check_code, severity, params, description)
SELECT d.dataset_id, v.check_code, v.severity::ingest.dq_outcome, v.params::jsonb, v.description
FROM (VALUES
 ('VN_CUSTOMS_TRADE_MONTHLY',  'value_non_negative',        'fail','{}','No negative trade values'),
 ('VN_CUSTOMS_TRADE_MONTHLY',  'groups_le_total',           'warn','{"tolerance_pct":0.5}','Sum of listed groups does not exceed the national total'),
 ('VN_CUSTOMS_TRADE_MONTHLY',  'unmapped_group',            'fail','{}','Every commodity group maps to VN_CUSTOMS_GOODS'),
 ('VN_CUSTOMS_TRADE_HALFMONTH','halves_reconcile_month',    'warn','{"tolerance_pct":2}','Two halves within 2% of the official month once it is out'),
 ('VN_NSO_SOCIOECON_MONTHLY',  'estimate_vs_customs',       'warn','{"tolerance_pct":5}','Estimate within 5% of Customs final for the same month'),
 ('UNCOMTRADE_VN_REPORTED',    'preview_cap_not_hit',       'fail','{"max_records":500}','A call that returns exactly 500 rows was cut off; split the query'),
 ('UNCOMTRADE_PARTNER_MIRROR', 'preview_cap_not_hit',       'fail','{"max_records":500}','A call that returns exactly 500 rows was cut off; split the query'),
 ('UNCOMTRADE_PARTNER_MIRROR', 'partner_code_known',        'fail','{}','Every reporter code maps to ref.geographies'),
 ('WB_WDI_TRADE_VN',           'single_country',            'fail','{"geo":"VNM"}','Only Viet Nam rows are loaded'),
 ('WB_WDI_TRADE_VN',           'value_non_negative',        'fail','{}','No negative values')
) AS v(dataset_code, check_code, severity, params, description)
JOIN catalog.source_datasets d ON d.dataset_code = v.dataset_code
ON CONFLICT DO NOTHING;
