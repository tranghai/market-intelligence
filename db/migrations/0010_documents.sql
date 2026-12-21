-- =====================================================================
-- 0010: documents (FTA texts saved by hand, trade news feeds) into doc.* and Qdrant.
-- Draft by Claude, 2026-12-21. Runs after 0009. Safe to run more than once, and safe on a
-- database that already has data: it adds one access policy and one connector row.
--
-- VN_LEGAL_FTA_TEXTS: files are given to the runner (--file, --source-url); the connector
-- reads PDF, .docx, HTML and text, splits by chapter and article, and queues the chunks for
-- the indexer (python -m mi.docs.index). The allowed domains are for fetching a text by its
-- address instead of a file: the legal database, the Ministry of Industry and Trade, and its
-- WTO and integration centre.
-- TRADE_NEWS already has its connector row (0006); this migration changes nothing there.
-- =====================================================================
\set ON_ERROR_STOP 1
BEGIN;

INSERT INTO catalog.access_policies (dataset_id, allow_domains, min_interval_s, daily_quota)
SELECT d.dataset_id, ARRAY['vbpl.vn', 'moit.gov.vn', 'www.moit.gov.vn', 'trungtamwto.vn'], 10.0, 100
FROM catalog.source_datasets d WHERE d.dataset_code = 'VN_LEGAL_FTA_TEXTS'
ON CONFLICT (dataset_id) DO NOTHING;

INSERT INTO catalog.connector_configs (dataset_id, connector_class, config)
SELECT d.dataset_id, 'mi.connectors.documents:LocalDocumentConnector',
       '{"doc_type": "legal_text", "sector_codes": ["EXPORT"], "chunk_chars": 1800}'::jsonb
FROM catalog.source_datasets d WHERE d.dataset_code = 'VN_LEGAL_FTA_TEXTS'
ON CONFLICT (dataset_id) DO NOTHING;

COMMIT;

SELECT d.dataset_code, c.connector_class, p.allow_domains, catalog.can_fetch(d.dataset_id) AS can_fetch
FROM catalog.source_datasets d
JOIN catalog.connector_configs c USING (dataset_id)
JOIN catalog.access_policies p USING (dataset_id)
WHERE d.dataset_code IN ('VN_LEGAL_FTA_TEXTS', 'TRADE_NEWS') ORDER BY 1;
