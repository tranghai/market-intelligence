-- =====================================================================
-- 0006: week 1 registry fixes. Draft by Claude, 2026-12-19.
-- Runs after seed_w1_export_catalog.sql. Safe to run more than once, and safe
-- on a database that already has data: it changes registry rows only.
--
--  1. Release lags and freshness SLAs from what the sources actually did:
--     - Customs official table by market and group (020.T) for 12/2025 was
--       printed 18/05/2026, about 140 days after the year closed -> lag 150, SLA 180.
--     - Comtrade, Viet Nam as reporter: the 2023 annual set came out 15/04/2025,
--       and 2024 was still missing in 10/2026 -> annual, lag 480, SLA 730,
--       and used for 2022-2023 history and cross-checks only.
--     - Comtrade partner mirror: 2025 annual sets came out from 28/04/2026 (USA)
--       to 22/09/2026 (China) -> annual, lag 150, SLA 300.
--  2. Partner mirror: 10 reporters (adds China, Korea, Netherlands, Belgium, UK)
--     and seafood and textile headings next to coffee.
--  3. New dataset TRADE_NEWS: RSS feeds from trade press, excerpts only. Feeds
--     are not chosen yet, so allow_domains is empty and nothing can be fetched
--     until a person adds feeds, reads each site's terms and approves.
--  4. VN_LEGAL_FTA_TEXTS narrowed to the FTAs and their rules of origin.
-- =====================================================================
\set ON_ERROR_STOP 1
BEGIN;

DO $$
BEGIN
  IF (SELECT count(*) FROM catalog.source_datasets
       WHERE dataset_code IN ('VN_CUSTOMS_TRADE_MONTHLY','UNCOMTRADE_VN_REPORTED',
                              'UNCOMTRADE_PARTNER_MIRROR','VN_LEGAL_FTA_TEXTS')) <> 4 THEN
    RAISE EXCEPTION 'week 1 datasets missing: run seeds/seed_w1_export_catalog.sql first';
  END IF;
END $$;

-- 1. Lags and SLAs -----------------------------------------------------------
UPDATE catalog.source_datasets SET
  name = 'Customs official trade by main commodity group and market',
  description = 'Official figures (tables 014.K and 020.T); FOB exports, CIF imports; by commodity group and by market. '
             || 'The table by market for a full year is printed about 4 to 5 months after the year closes. Revises earlier months.',
  release_lag_days = 150, freshness_sla_days = 180
WHERE dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY';

UPDATE catalog.source_datasets SET
  description = 'Viet Nam as reporter, annual, HS detail for the pilot headings. Comtrade had Viet Nam data only to 2023 '
             || 'in 10/2026, so this set is used for 2022-2023 history and cross-checks; 2024 onward comes from the partner mirror.',
  endpoint = 'https://comtradeapi.un.org/public/v1/preview/C/A/HS',
  frequency = 'annual', schedule_cron = '0 9 1 * *',
  release_lag_days = 480, freshness_sla_days = 730
WHERE dataset_code = 'UNCOMTRADE_VN_REPORTED';

UPDATE catalog.source_datasets SET
  description = 'Partner countries as reporter, Viet Nam as partner, annual; usually CIF and on partner timing. '
             || '10 partners: USA, China, Japan, Korea, Netherlands, Germany, Italy, Spain, Belgium, UK.',
  endpoint = 'https://comtradeapi.un.org/public/v1/preview/C/A/HS',
  frequency = 'annual', schedule_cron = '0 9 * * 1',
  release_lag_days = 150, freshness_sla_days = 300
WHERE dataset_code = 'UNCOMTRADE_PARTNER_MIRROR';

UPDATE catalog.connector_configs c SET config = jsonb_build_object(
    'reporterCode', '704', 'flowCode', 'X', 'freq', 'A',
    'cmdCode', jsonb_build_array('TOTAL','0901','2101','03','0304','0306','1604','1605','61','62','6109','6203','8471','8517','8542'),
    'max_records', 500)
FROM catalog.source_datasets d
WHERE d.dataset_id = c.dataset_id AND d.dataset_code = 'UNCOMTRADE_VN_REPORTED';

-- 2. Mirror: 10 partners, coffee + seafood + textiles -------------------------
UPDATE catalog.connector_configs c SET config = jsonb_build_object(
    'partnerCode', '704', 'flowCode', 'M', 'freq', 'A',
    'cmdCode', jsonb_build_array('TOTAL','0901','2101','03','0304','0306','1604','1605','61','62'),
    'reporters', jsonb_build_array('842','156','392','410','528','276','380','724','56','826'),
    'max_records', 500)
FROM catalog.source_datasets d
WHERE d.dataset_id = c.dataset_id AND d.dataset_code = 'UNCOMTRADE_PARTNER_MIRROR';

-- 3. TRADE_NEWS ---------------------------------------------------------------
INSERT INTO catalog.data_sources (source_code, name, publisher, publisher_type, homepage_url, country_code, default_authority_score)
VALUES ('VN_TRADE_PRESS', 'Vietnamese trade and business press', 'Several publishers (feeds chosen in week 0)', 'media', NULL, 'VN', 0.60)
ON CONFLICT (source_code) DO NOTHING;

INSERT INTO catalog.source_datasets
  (source_id, dataset_code, name, description, access_method, endpoint, frequency, schedule_cron,
   license_id, content_retention, release_lag_days, freshness_sla_days, release_calendar_url)
SELECT s.source_id, 'TRADE_NEWS', 'Trade news (RSS, excerpts only)',
       'Headline, link, date and a short excerpt from trade press feeds; used for context and recent events, never as the source '
    || 'of a trade figure. Feeds are added one by one after the site''s terms are read (VERIFY each).',
       'rss', NULL, 'daily', '0 */6 * * *', NULL, 'excerpt_only', 0, 7, NULL
FROM catalog.data_sources s WHERE s.source_code = 'VN_TRADE_PRESS'
ON CONFLICT (dataset_code) DO NOTHING;

INSERT INTO catalog.dataset_rights
  (dataset_id, may_access, may_store_raw, may_transform, may_embed, may_quote, excerpt_max_chars,
   may_commercial_use, may_redistribute, attribution_required, cite_only, basis)
SELECT d.dataset_id, true, false, true, true, true, 300, NULL, false, true, false,
       'News articles are copyrighted: keep headline, link, date and an excerpt of up to 300 characters; '
    || 'always link the article. Read each site''s terms before its feed is added.'
FROM catalog.source_datasets d WHERE d.dataset_code = 'TRADE_NEWS'
ON CONFLICT (dataset_id) DO NOTHING;

INSERT INTO catalog.access_policies (dataset_id, allow_domains, min_interval_s, daily_quota)
SELECT d.dataset_id, ARRAY[]::text[], 30.0, 100
FROM catalog.source_datasets d WHERE d.dataset_code = 'TRADE_NEWS'
ON CONFLICT (dataset_id) DO NOTHING;

INSERT INTO catalog.connector_configs (dataset_id, connector_class, config)
SELECT d.dataset_id, 'mi.connectors.rss:FeedConnector', '{"feeds":[],"excerpt_chars":300,"keep_days":365}'::jsonb
FROM catalog.source_datasets d WHERE d.dataset_code = 'TRADE_NEWS'
ON CONFLICT (dataset_id) DO NOTHING;

-- 4. Legal texts: FTAs and rules of origin only --------------------------------
UPDATE catalog.source_datasets SET
  name = 'Free trade agreements and rules of origin',
  description = 'For the MVP: texts of the FTAs Viet Nam applies to its main markets (e.g. EVFTA, CPTPP, RCEP, UKVFTA) '
             || 'and the circulars on rules of origin; uploaded by hand. Tariff decrees and other trade law come later.'
WHERE dataset_code = 'VN_LEGAL_FTA_TEXTS';

COMMIT;

SELECT dataset_code, frequency, release_lag_days AS lag, freshness_sla_days AS sla, license_status
FROM catalog.source_datasets
WHERE dataset_code IN ('VN_CUSTOMS_TRADE_MONTHLY','UNCOMTRADE_VN_REPORTED','UNCOMTRADE_PARTNER_MIRROR','VN_LEGAL_FTA_TEXTS','TRADE_NEWS')
ORDER BY dataset_code;
