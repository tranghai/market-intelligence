-- Checks for a freshly built database. Draft by Claude, 2026-12-17.
-- Everything runs inside one transaction and is rolled back, so it leaves no data.
-- Each check prints PASS or raises an error.
\set ON_ERROR_STOP 1
BEGIN;

CREATE TEMP TABLE _r (n int, check_name text, ok boolean) ON COMMIT DROP;

-- 1. Objects from every migration exist
INSERT INTO _r SELECT 1, 'objects from 0001 to 0004 exist',
  to_regclass('research.claims') IS NOT NULL AND to_regclass('ref.facilities') IS NOT NULL
  AND to_regclass('catalog.dataset_rights') IS NOT NULL AND to_regclass('catalog.v_registry_gaps') IS NOT NULL;

-- 2. Week 1 registry: 7 datasets, all pending, all with a rights row
INSERT INTO _r SELECT 2, 'week 1 datasets registered, pending review, rights proposed',
  (SELECT count(*) FROM catalog.source_datasets d JOIN catalog.dataset_rights r USING (dataset_id)
    WHERE d.license_status = 'PENDING_REVIEW') = 7;

-- 3. Nothing may be fetched before approval
INSERT INTO _r SELECT 3, 'no dataset can be fetched before approval',
  NOT EXISTS (SELECT 1 FROM catalog.source_datasets WHERE catalog.can_fetch(dataset_id));

-- 4. Approval needs a terms URL, and then opens fetching
CREATE TEMP TABLE _u ON COMMIT DROP AS
  WITH u AS (INSERT INTO core.app_users (email, display_name) VALUES ('reviewer@example.invalid','Test reviewer') RETURNING user_id)
  SELECT user_id FROM u;
SELECT catalog.approve_dataset('WB_WDI_TRADE_VN', (SELECT user_id FROM _u), 'APPROVED',
       'https://datacatalog.worldbank.org/public-licenses', 'test approval') \g /dev/null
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
SELECT set_config('app.tenant_id', gen_random_uuid()::text, true) \g /dev/null
SELECT count(*) AS seen FROM obs.v_latest_observations WHERE dimensions ? 'chk' \gset
RESET ROLE;
INSERT INTO _r SELECT 9, 'other tenant sees shared row only, through the view', :seen = 1;
SELECT n, check_name, CASE WHEN ok THEN 'PASS' ELSE 'FAIL' END AS result FROM _r ORDER BY n;
DO $$ BEGIN IF EXISTS (SELECT 1 FROM _r WHERE NOT ok) THEN RAISE EXCEPTION 'some checks failed'; END IF; END $$;
ROLLBACK;
