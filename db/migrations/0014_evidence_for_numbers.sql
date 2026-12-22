-- =====================================================================
-- 0014: Evidence for every number. Draft by Claude, 2026-12-22.
-- Runs after 0013. Safe to run more than once, and safe on a database that already has data.
--
-- Until now only rows read from a printed table or sentence (Customs PDF, NSO report) got an
-- evidence row, and only when the value was new or changed. World Bank and Comtrade figures, and
-- everything from the 2022-2025 baseline file, had none, so query_metric returned evidence_id null
-- for them, including the largest 2025 markets, and a brief could not cite them.
--
-- evidence.cover_numbers(dataset): adds one evidence row for each latest trade flow or observation
-- that has none, from what the row already stores: its raw file, that file's address, its release
-- and its keys. It never invents a quote (quote_excerpt stays NULL). A figure that came through a
-- compiled file of another dataset (the baseline CSV) is marked citation_hop 1, and origin_* names
-- the publisher and the table given in the release note. The loaders call it after every load; this
-- migration calls it once for the rows already there.
-- =====================================================================
\set ON_ERROR_STOP 1
BEGIN;

CREATE OR REPLACE FUNCTION evidence.cover_numbers(p_dataset uuid DEFAULT NULL)
RETURNS integer LANGUAGE plpgsql AS $$
DECLARE n_trade integer; n_obs integer;
BEGIN
  INSERT INTO evidence.evidence_items
    (kind, target_id, target_period_start, raw_asset_id, dataset_id, locator, source_url, retrieved_at,
     content_hash, origin_publisher, origin_title, citation_hop)
  SELECT 'trade_flow', t.flow_id, t.period_start, a.raw_asset_id, t.dataset_id, k.loc, a.source_url, a.fetched_at,
         encode(sha256(convert_to((k.loc || jsonb_build_object('value_usd', t.trade_value_usd,
                                   'net_weight_kg', t.net_weight_kg))::text, 'UTF8')), 'hex'),
         s.publisher, rel.notes, CASE WHEN a.dataset_id = t.dataset_id THEN 0 ELSE 1 END
  FROM obs.trade_flows t
  JOIN ingest.raw_assets a ON a.raw_asset_id = t.raw_asset_id
  JOIN obs.dataset_releases rel ON rel.release_id = t.release_id
  JOIN catalog.source_datasets d ON d.dataset_id = t.dataset_id
  JOIN catalog.data_sources s ON s.source_id = d.source_id
  JOIN ref.geographies rg ON rg.geo_id = t.reporter_geo_id
  JOIN ref.geographies pg ON pg.geo_id = t.partner_geo_id
  JOIN ref.classification_codes c ON c.class_id = t.class_id
  CROSS JOIN LATERAL (SELECT jsonb_build_object(
      'reporter', rg.code, 'partner', pg.code, 'flow', t.flow_code, 'commodity', c.system_code || ':' || c.code,
      'period_start', t.period_start, 'period_end', t.period_end, 'frequency', t.frequency,
      'dimensions', t.dimensions, 'release_date', rel.release_date) AS loc) k
  WHERE t.is_latest AND (p_dataset IS NULL OR t.dataset_id = p_dataset)
    AND NOT EXISTS (SELECT 1 FROM evidence.evidence_items e WHERE e.kind = 'trade_flow' AND e.target_id = t.flow_id)
  ON CONFLICT (kind, target_id, content_hash) DO NOTHING;
  GET DIAGNOSTICS n_trade = ROW_COUNT;

  INSERT INTO evidence.evidence_items
    (kind, target_id, target_period_start, raw_asset_id, dataset_id, locator, source_url, retrieved_at,
     content_hash, origin_publisher, origin_title, citation_hop)
  SELECT 'observation', o.observation_id, o.period_start, a.raw_asset_id, o.dataset_id, k.loc, a.source_url, a.fetched_at,
         encode(sha256(convert_to((k.loc || jsonb_build_object('value', o.value, 'unit', o.unit_code))::text,
                                  'UTF8')), 'hex'),
         s.publisher, rel.notes, CASE WHEN a.dataset_id = o.dataset_id THEN 0 ELSE 1 END
  FROM obs.indicator_observations o
  JOIN ingest.raw_assets a ON a.raw_asset_id = o.raw_asset_id
  JOIN obs.dataset_releases rel ON rel.release_id = o.release_id
  JOIN catalog.source_datasets d ON d.dataset_id = o.dataset_id
  JOIN catalog.data_sources s ON s.source_id = d.source_id
  JOIN ref.indicators i ON i.indicator_id = o.indicator_id
  JOIN ref.geographies g ON g.geo_id = o.geo_id
  CROSS JOIN LATERAL (SELECT jsonb_build_object(
      'indicator', i.indicator_code, 'geo', g.code, 'period_start', o.period_start, 'period_end', o.period_end,
      'frequency', o.frequency, 'dimensions', o.dimensions, 'release_date', rel.release_date)
      || COALESCE(o.source_locator, '{}'::jsonb) AS loc) k
  WHERE o.is_latest AND (p_dataset IS NULL OR o.dataset_id = p_dataset)
    AND NOT EXISTS (SELECT 1 FROM evidence.evidence_items e WHERE e.kind = 'observation' AND e.target_id = o.observation_id)
  ON CONFLICT (kind, target_id, content_hash) DO NOTHING;
  GET DIAGNOSTICS n_obs = ROW_COUNT;
  RETURN n_trade + n_obs;
END $$;
COMMENT ON FUNCTION evidence.cover_numbers(uuid) IS
  'Adds an evidence row to each latest trade flow or observation that has none; returns how many were added.';

SELECT evidence.cover_numbers() AS evidence_rows_added;
COMMIT;
