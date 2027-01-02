-- =====================================================================
-- 0025: PORT_CARGO_TONNES also has the first months of a year.
-- Draft by Claude, 2027-01-02. Runs after 0024. Safe to run more than once, and safe on a database that has data.
--
-- The Ministry of Construction gives cargo through the seaports alone for 8 months of 2026. The definition is what a
-- model reads to choose between the two indicators.
-- =====================================================================
\set ON_ERROR_STOP 1
BEGIN;

UPDATE ref.indicators
SET definition = 'Seaports only; full years and the first months of a year. ALL_PORTS_CARGO_TONNES also has the inland ports'
WHERE indicator_code = 'PORT_CARGO_TONNES';

COMMIT;
