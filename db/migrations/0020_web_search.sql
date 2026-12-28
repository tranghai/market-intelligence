-- =====================================================================
-- 0020: Web search as a dataset, so that approval, domains and quota follow the same rules as other sources.
-- Draft by Claude, 2026-12-29. Runs after 0019. Safe to run more than once.
--
-- The gateway asks Tavily only when the loaded data has no answer. It keeps the address, title, time and
-- fingerprint (SHA-256) of what it was shown, never the text: Tavily's API agreement does not allow storing results.
-- There is no file behind the raw_assets row (object_key starts with web/).
-- PENDING_REVIEW like the others: read Tavily's terms and those of the five sites, then catalog.approve_dataset(...).
-- =====================================================================
\set ON_ERROR_STOP 1
BEGIN;

INSERT INTO catalog.data_sources (source_code, name, publisher, publisher_type, homepage_url, default_authority_score)
VALUES ('WEB_SEARCH', 'Web pages found through Tavily', 'Several publishers', 'commercial', 'https://tavily.com', 0.40)
ON CONFLICT (source_code) DO NOTHING;

INSERT INTO catalog.source_datasets
  (source_id, dataset_code, name, description, access_method, endpoint, frequency, content_retention)
SELECT s.source_id, 'WEB_SEARCH', 'Web search (reviewed domains, addresses only)',
       'Excerpts of pages on reviewed official sites, searched while someone asks and only when the loaded data has no '
    || 'answer. Unreviewed: shown apart, never used in a calculation with loaded figures.',
       'web_search', 'https://api.tavily.com/search', 'irregular', 'metadata_only'
FROM catalog.data_sources s WHERE s.source_code = 'WEB_SEARCH'
ON CONFLICT (dataset_code) DO NOTHING;

INSERT INTO catalog.dataset_rights
  (dataset_id, may_access, may_store_raw, may_transform, may_embed, may_quote, excerpt_max_chars,
   may_commercial_use, may_redistribute, attribution_required, cite_only, basis)
SELECT d.dataset_id, true, false, true, false, false, 1500, NULL, false, true, true,
       'Read up to 1500 characters of a page while answering, keep none of it; always link the page (VERIFY the terms).'
FROM catalog.source_datasets d WHERE d.dataset_code = 'WEB_SEARCH'
ON CONFLICT (dataset_id) DO NOTHING;

INSERT INTO catalog.access_policies (dataset_id, allow_domains, min_interval_s, daily_quota)
SELECT d.dataset_id, ARRAY['customs.gov.vn','nso.gov.vn','moit.gov.vn','vbpl.vn','trungtamwto.vn'], 1, 40
FROM catalog.source_datasets d WHERE d.dataset_code = 'WEB_SEARCH'
ON CONFLICT (dataset_id) DO NOTHING;

-- Searches made today, for the daily quota. mi_app may add to ops.api_usage but not read it: the function gives one number.
CREATE OR REPLACE FUNCTION ops.calls_today(p_provider text) RETURNS bigint
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
  SELECT COALESCE(sum(units), 0) FROM ops.api_usage WHERE provider = p_provider AND created_at >= current_date
$$;
REVOKE ALL ON FUNCTION ops.calls_today(text) FROM PUBLIC;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mi_app') THEN
    GRANT EXECUTE ON FUNCTION ops.calls_today(text) TO mi_app;
  END IF;
END $$;

COMMIT;

SELECT d.dataset_code, d.license_status, p.allow_domains, p.daily_quota
FROM catalog.source_datasets d JOIN catalog.access_policies p USING (dataset_id) WHERE d.dataset_code = 'WEB_SEARCH';
