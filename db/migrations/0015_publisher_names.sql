-- =====================================================================
-- 0015: Publisher names used in citations. Draft by Claude, 2026-12-22.
-- Runs after 0014. Safe to run more than once: a name already changed by hand is left alone.
--
-- The week 1 seed stored two draft names with "(VERIFY current name)", and get_evidence prints the
-- publisher in every citation. Names confirmed by the project owner on 2026-12-22.
-- Evidence rows keep the publisher they were written with (evidence_items is append-only); the
-- gateway shows the source's current name in place of a draft one.
-- =====================================================================
\set ON_ERROR_STOP 1
BEGIN;
UPDATE catalog.data_sources SET publisher = 'Cục Hải quan'
WHERE source_code = 'VN_CUSTOMS' AND publisher = 'Cuc Hai quan (VERIFY current name)';
UPDATE catalog.data_sources SET publisher = 'Cục Thống kê'
WHERE source_code = 'VN_NSO' AND publisher = 'Cuc Thong ke (VERIFY current name)';
SELECT source_code, publisher FROM catalog.data_sources WHERE source_code IN ('VN_CUSTOMS', 'VN_NSO') ORDER BY 1;
COMMIT;
