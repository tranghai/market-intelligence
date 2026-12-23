-- =====================================================================
-- 0019: Hong Kong and Canada join the reporters of the partner mirror.
-- Draft by Claude, 2026-12-23. Runs after 0018. Safe to run more than once.
--
-- Until now they had only Viet Nam's exports for a few HS chapters, from the baseline files. As reporters
-- they get both flows and every chapter, like the other 17. Hong Kong was Viet Nam's fifth export market
-- in 2025 (Customs, 020.T). Much of its trade is re-export, so expect a wide gap to Viet Nam's figures.
-- =====================================================================
\set ON_ERROR_STOP 1
BEGIN;

UPDATE catalog.connector_configs c
SET config = c.config || '{"reporters": ["842","156","392","410","528","276","380","724","56","826","490","764","360","458","702","36","699","344","124"]}'
FROM catalog.source_datasets d
WHERE d.dataset_id = c.dataset_id AND d.dataset_code = 'UNCOMTRADE_PARTNER_MIRROR';

UPDATE catalog.source_datasets SET
  description = 'Partner countries as reporter, Viet Nam as partner, annual, on partner timing. Flow M (usually CIF) is what '
             || 'the partner bought from Viet Nam, flow X (FOB) what it sold to Viet Nam. 19 partners: USA, China, Japan, '
             || 'Korea, Netherlands, Germany, Italy, Spain, Belgium, UK, Taiwan, Thailand, Indonesia, Malaysia, Singapore, '
             || 'Australia, India, Hong Kong, Canada.'
WHERE dataset_code = 'UNCOMTRADE_PARTNER_MIRROR';

COMMIT;

SELECT d.dataset_code, jsonb_array_length(c.config->'reporters') AS reporters
FROM catalog.connector_configs c JOIN catalog.source_datasets d USING (dataset_id)
WHERE d.dataset_code = 'UNCOMTRADE_PARTNER_MIRROR';
