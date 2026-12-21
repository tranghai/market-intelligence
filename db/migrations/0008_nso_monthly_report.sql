-- =====================================================================
-- 0008: NSO monthly report connector settings. Draft by Claude, 2026-12-21.
-- Runs after 0007. Safe to run more than once, and safe on a database that
-- already has data: it changes two registry rows.
--
-- The report pages have irregular addresses (some under /bai-top/, one under
-- /tin-tuc-thong-ke/, one slug even says 2025 for a 2026 report), so the
-- connector reads the tag page that lists them, takes the newest reports by
-- title, and reads the month from the title (checked 2026-12-21).
-- =====================================================================
UPDATE catalog.source_datasets
SET endpoint = 'https://www.nso.gov.vn/tag/bao-cao-tinh-hinh-kinh-te-xa-hoi-hang-thang/'
WHERE dataset_code = 'VN_NSO_SOCIOECON_MONTHLY';

UPDATE catalog.connector_configs c
SET config = c.config || jsonb_build_object(
      'listing_url', 'https://www.nso.gov.vn/tag/bao-cao-tinh-hinh-kinh-te-xa-hoi-hang-thang/')
FROM catalog.source_datasets d
WHERE d.dataset_id = c.dataset_id AND d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY';

SELECT d.dataset_code, d.endpoint, c.connector_class, c.config
FROM catalog.connector_configs c JOIN catalog.source_datasets d USING (dataset_id)
WHERE d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY';
