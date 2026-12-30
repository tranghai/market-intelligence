-- Checks for a freshly built database.
-- Everything runs inside one transaction and is rolled back, so it leaves no data.
-- Each check prints PASS or raises an error.
\set ON_ERROR_STOP 1
BEGIN;

CREATE TEMP TABLE _r (n int, check_name text, ok boolean) ON COMMIT DROP;

-- 1. Objects from 0001 to 0004 exist
INSERT INTO _r SELECT 1, 'objects from 0001 to 0004 exist',
  to_regclass('research.claims') IS NOT NULL AND to_regclass('ref.facilities') IS NOT NULL
  AND to_regclass('catalog.dataset_rights') IS NOT NULL AND to_regclass('catalog.v_registry_gaps') IS NOT NULL;

-- 2. Registry: 17 datasets (7 + TRADE_NEWS from 0006 + WEB_SEARCH from 0020 + 5 from 0021 + 3 from 0022), all pending, all with a rights row
INSERT INTO _r SELECT 2, 'datasets registered, pending review, rights proposed',
  (SELECT count(*) FROM catalog.source_datasets d JOIN catalog.dataset_rights r USING (dataset_id)
    WHERE d.license_status = 'PENDING_REVIEW') = 17;

-- 3. Nothing may be fetched before approval
INSERT INTO _r SELECT 3, 'no dataset can be fetched before approval',
  NOT EXISTS (SELECT 1 FROM catalog.source_datasets WHERE catalog.can_fetch(dataset_id));

-- 4. Approval needs a terms URL, and then opens fetching
CREATE TEMP TABLE _u ON COMMIT DROP AS
  WITH u AS (INSERT INTO core.app_users (email, display_name) VALUES ('reviewer@example.invalid','Test reviewer') RETURNING user_id)
  SELECT user_id FROM u;
SELECT catalog.approve_dataset('WB_WDI_TRADE_VN', (SELECT user_id FROM _u), 'APPROVED',
       'https://datacatalog.worldbank.org/public-licenses', 'test approval') AS approved \gset ignore_
INSERT INTO _r SELECT 4, 'approval records a review and opens fetching',
  catalog.can_fetch((SELECT dataset_id FROM catalog.source_datasets WHERE dataset_code = 'WB_WDI_TRADE_VN'))
  AND EXISTS (SELECT 1 FROM catalog.license_reviews)
  AND EXISTS (SELECT 1 FROM ops.audit_events WHERE action = 'license_review');

-- 5. Registry gaps view lists what is missing
INSERT INTO _r SELECT 5, 'registry gaps shown for pending datasets',
  (SELECT 'not_approved' = ANY (gaps) FROM catalog.v_registry_gaps WHERE dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY')
  AND (SELECT gaps = '{}' FROM catalog.v_registry_gaps WHERE dataset_code = 'WB_WDI_TRADE_VN');

-- 6. Comparable groups: Customs, NSO and Comtrade VN-reported share a group; mirror data does not
INSERT INTO _r SELECT 6, 'mirror data kept in its own comparability group',
  (SELECT count(DISTINCT comparability_group) FROM catalog.dataset_indicator_map m
     JOIN ref.indicators i USING (indicator_id) WHERE i.indicator_code = 'EXPORT_VALUE') = 2;

-- 7. Retention trigger: excerpt-only text longer than the limit is refused
SAVEPOINT s7;
DO $$
DECLARE ds uuid; ra uuid; dv uuid; ver uuid;
BEGIN
  INSERT INTO catalog.source_datasets (source_id, dataset_code, name, access_method, content_retention)
  SELECT source_id, 'CHECK_NEWS', 'check', 'rss', 'excerpt_only' FROM catalog.data_sources LIMIT 1 RETURNING dataset_id INTO ds;
  INSERT INTO ingest.raw_assets (dataset_id, object_key, sha256, fetched_at) VALUES (ds, 'raw/check/1', repeat('a',64), now()) RETURNING raw_asset_id INTO ra;
  INSERT INTO doc.documents (dataset_id) VALUES (ds) RETURNING document_id INTO dv;
  INSERT INTO doc.document_versions (document_id, version_no, raw_asset_id, content_retention) VALUES (dv, 1, ra, 'excerpt_only') RETURNING version_id INTO ver;
  BEGIN
    INSERT INTO doc.document_chunks (version_id, chunk_no, text, text_sha256, embedding_model, qdrant_collection)
    VALUES (ver, 1, repeat('x', 400), repeat('b',64), 'bge-m3', 'mi_chunks_v1');
    RAISE EXCEPTION 'retention trigger did not fire';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM = 'retention trigger did not fire' THEN RAISE; END IF;
  END;
END $$;
ROLLBACK TO SAVEPOINT s7;
INSERT INTO _r VALUES (7, 'excerpt-only chunk over the limit refused', true);  -- reached only if the DO block passed

-- 8. Evidence is append-only
SAVEPOINT s8;
DO $$
DECLARE ds uuid; ra uuid; ev uuid;
BEGIN
  SELECT dataset_id INTO ds FROM catalog.source_datasets WHERE dataset_code = 'WB_WDI_TRADE_VN';
  INSERT INTO ingest.raw_assets (dataset_id, object_key, sha256, fetched_at) VALUES (ds, 'raw/check/2', repeat('c',64), now()) RETURNING raw_asset_id INTO ra;
  INSERT INTO evidence.evidence_items (kind, target_id, raw_asset_id, dataset_id, retrieved_at, content_hash)
  VALUES ('raw_asset', ra, ra, ds, now(), repeat('d',64)) RETURNING evidence_id INTO ev;
  BEGIN
    UPDATE evidence.evidence_items SET source_url = 'changed' WHERE evidence_id = ev;
    RAISE EXCEPTION 'evidence update was allowed';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM = 'evidence update was allowed' THEN RAISE; END IF;
  END;
END $$;
ROLLBACK TO SAVEPOINT s8;
INSERT INTO _r VALUES (8, 'evidence update refused', true);  -- reached only if the DO block passed

-- 9. Tenant isolation through a view, as the app role
CREATE TEMP TABLE _t ON COMMIT DROP AS
  WITH t AS (INSERT INTO core.tenants (code, name) VALUES ('chk_a','A') RETURNING tenant_id)
  SELECT tenant_id AS a FROM t;
DO $$
DECLARE ds uuid; ra uuid; rel uuid; ind uuid; geo uuid; ta uuid;
BEGIN
  SELECT a INTO ta FROM _t;
  SELECT dataset_id INTO ds FROM catalog.source_datasets WHERE dataset_code = 'WB_WDI_TRADE_VN';
  SELECT indicator_id INTO ind FROM ref.indicators WHERE indicator_code = 'MERCH_EXPORT_VALUE_WDI';
  SELECT geo_id INTO geo FROM ref.geographies WHERE code = 'VNM';
  INSERT INTO ingest.raw_assets (dataset_id, object_key, sha256, fetched_at) VALUES (ds, 'raw/check/3', repeat('e',64), now()) RETURNING raw_asset_id INTO ra;
  INSERT INTO obs.dataset_releases (dataset_id, release_date, reference_period) VALUES (ds, current_date, 'chk') RETURNING release_id INTO rel;
  INSERT INTO obs.indicator_observations (indicator_id, geo_id, period_start, period_end, frequency, value, unit_code, release_id, raw_asset_id, dataset_id, tenant_id, dimensions)
  VALUES (ind, geo, '2025-01-01', '2025-12-31', 'Y', 1, 'USD', rel, ra, ds, ta, '{"chk":"private"}'),
         (ind, geo, '2025-01-01', '2025-12-31', 'Y', 2, 'USD', rel, ra, ds, NULL, '{"chk":"shared"}');
END $$;
SET LOCAL ROLE mi_app;
SELECT set_config('app.tenant_id', gen_random_uuid()::text, true) AS tenant \gset ignore_
SELECT count(*) AS seen FROM obs.v_latest_observations WHERE dimensions ? 'chk' \gset
RESET ROLE;
INSERT INTO _r SELECT 9, 'other tenant sees shared row only, through the view', :seen = 1;
-- 10. Objects from 0005 exist
INSERT INTO _r SELECT 10, 'objects from 0005 exist (FX, metrics, estimates, relationships, reviews, PDP register, eval)',
  to_regclass('ref.fx_rates') IS NOT NULL AND to_regclass('ref.metric_definitions') IS NOT NULL
  AND to_regclass('obs.estimate_methods') IS NOT NULL AND to_regclass('entity.company_relationships') IS NOT NULL
  AND to_regclass('obs.review_aggregates') IS NOT NULL AND to_regclass('doc.review_excerpts') IS NOT NULL
  AND to_regclass('catalog.personal_data_register') IS NOT NULL AND to_regclass('eval.v_eval_summary') IS NOT NULL;

-- 11. Provinces: 34 current, 63 old, every old one maps to exactly one current one
INSERT INTO _r SELECT 11, '34 current provinces, 63 old, each old one mapped once',
  (SELECT count(*) FROM ref.geographies WHERE code_system = 'VN_ADMIN_2025' AND admin_level = 1 AND valid_to IS NULL) = 34
  AND (SELECT count(*) FROM ref.geographies WHERE code_system = 'VN_ADMIN_2004' AND valid_to = '2025-06-30') = 63
  AND (SELECT count(*) FROM (SELECT o.geo_id FROM ref.geographies o
         JOIN ref.geography_crosswalk x ON x.from_geo_id = o.geo_id
         JOIN ref.geographies n ON n.geo_id = x.to_geo_id AND n.code_system = 'VN_ADMIN_2025'
         WHERE o.code_system = 'VN_ADMIN_2004' GROUP BY o.geo_id HAVING count(*) = 1 AND sum(x.weight) = 1) q) = 63
  AND (SELECT n.code FROM ref.geography_crosswalk x
         JOIN ref.geographies o ON o.geo_id = x.from_geo_id AND o.code_system = 'VN_ADMIN_2004' AND o.code = '74'
         JOIN ref.geographies n ON n.geo_id = x.to_geo_id) = '79';   -- Bình Dương is now part of HCMC

-- 12. FX: conversion both ways, NULL when no rate covers the date
SAVEPOINT s12;
INSERT INTO ref.fx_rates (base_currency, quote_currency, rate_type, frequency, period_start, period_end, rate, dataset_id)
SELECT 'USD', 'VND', 'period_average', 'Y', '2025-01-01', '2025-12-31', 25000, dataset_id
FROM catalog.source_datasets WHERE dataset_code = 'WB_WDI_TRADE_VN';
SELECT ref.fx_convert(2, 'USD', 'VND', '2025-06-30') = 50000
   AND ref.fx_convert(50000, 'VND', 'USD', '2025-06-30') = 2
   AND ref.fx_convert(2, 'USD', 'VND', '2019-06-30') IS NULL AS fx_ok \gset
ROLLBACK TO SAVEPOINT s12;
INSERT INTO _r SELECT 12, 'FX converts both ways and never guesses a missing rate', :'fx_ok'::boolean;

-- 13. Guards: no self-relationship, agents only propose, review excerpts short and scrubbed
SAVEPOINT s13;
DO $$
DECLARE a uuid; b uuid; ds uuid; ra uuid; agg uuid; ok int := 0;
BEGIN
  INSERT INTO entity.companies (canonical_name) VALUES ('Check A') RETURNING company_id INTO a;
  INSERT INTO entity.companies (canonical_name) VALUES ('Check B') RETURNING company_id INTO b;
  BEGIN
    INSERT INTO entity.company_relationships (from_company_id, to_company_id, relation_type, basis) VALUES (a, a, 'competitor', 'analyst');
  EXCEPTION WHEN check_violation THEN ok := ok + 1; END;
  BEGIN
    INSERT INTO entity.company_relationships (from_company_id, to_company_id, relation_type, basis, status) VALUES (a, b, 'competitor', 'agent_inferred', 'approved');
  EXCEPTION WHEN check_violation THEN ok := ok + 1; END;
  INSERT INTO catalog.source_datasets (source_id, dataset_code, name, access_method, content_retention)
  SELECT source_id, 'CHECK_REVIEWS', 'check', 'rss', 'excerpt_only' FROM catalog.data_sources LIMIT 1 RETURNING dataset_id INTO ds;
  INSERT INTO ingest.raw_assets (dataset_id, object_key, sha256, fetched_at) VALUES (ds, 'raw/check/r', repeat('f',64), now()) RETURNING raw_asset_id INTO ra;
  INSERT INTO obs.review_aggregates (dataset_id, raw_asset_id, platform, subject_kind, company_id, period_start, period_end, review_count, rating_avg)
  VALUES (ds, ra, 'check', 'company', a, '2026-01-01', '2026-06-30', 10, 4.2) RETURNING aggregate_id INTO agg;
  INSERT INTO doc.review_excerpts (aggregate_id, text, pii_scrubbed, posted_month) VALUES (agg, 'Cà phê ngon, giá hơi cao', true, '2026-03-01');
  BEGIN
    INSERT INTO doc.review_excerpts (aggregate_id, text, pii_scrubbed) VALUES (agg, 'Gọi tôi 0912 345 678 nhé', true);
  EXCEPTION WHEN check_violation THEN ok := ok + 1; END;
  BEGIN
    INSERT INTO doc.review_excerpts (aggregate_id, text, pii_scrubbed) VALUES (agg, repeat('x', 301), true);
  EXCEPTION WHEN check_violation THEN ok := ok + 1; END;
  IF ok <> 4 THEN RAISE EXCEPTION 'only % of 4 guards fired', ok; END IF;
END $$;
ROLLBACK TO SAVEPOINT s13;
INSERT INTO _r VALUES (13, 'self-link, agent approval, phone number and long excerpt refused', true);  -- reached only if the DO block passed

-- 14. Personal data: a dataset flagged as holding personal data shows a gap until registered
SAVEPOINT s14;
UPDATE catalog.source_datasets SET contains_personal_data = true WHERE dataset_code = 'WB_WDI_TRADE_VN';
SELECT EXISTS (SELECT 1 FROM catalog.v_personal_data_gaps WHERE dataset_code = 'WB_WDI_TRADE_VN' AND gap = 'no_register_entry') AS pdp_ok \gset
ROLLBACK TO SAVEPOINT s14;
INSERT INTO _r SELECT 14, 'personal data gap shown until the dataset is registered', :'pdp_ok'::boolean;

SELECT n, check_name, CASE WHEN ok THEN 'PASS' ELSE 'FAIL' END AS result FROM _r ORDER BY n;
DO $$ BEGIN IF EXISTS (SELECT 1 FROM _r WHERE NOT ok) THEN RAISE EXCEPTION 'some checks failed'; END IF; END $$;
ROLLBACK;
