-- =====================================================================
-- 0024: What some indicators count.
-- Draft by Claude, 2026-12-31. Runs after 0023. Safe to run more than once, and safe on a database that has data.
--
-- A model chooses indicators by their name and definition. Without these it took the sales of four platforms for those
-- of a single one, and did not see that one figure for port cargo leaves out the inland ports.
-- =====================================================================
\set ON_ERROR_STOP 1
BEGIN;

UPDATE ref.indicators i SET definition = v.definition
FROM (VALUES
 ('ECOM_PLATFORM_SALES', 'Shopee, TikTok Shop, Lazada and Tiki added up; quarters, year to date and full years. Not split by platform'),
 ('ECOM_UNITS_SOLD', 'Products sold on Shopee, TikTok Shop, Lazada and Tiki together'),
 ('ECOM_ACTIVE_SHOPS', 'Shops with at least one order in the period on Shopee, TikTok Shop, Lazada and Tiki together'),
 ('PORT_CARGO_TONNES', 'Seaports only, full years; ALL_PORTS_CARGO_TONNES also has the inland ports and the first months of a year'),
 ('ALL_PORTS_CARGO_TONNES', 'Seaports and inland waterway ports together; full years and the first months of a year'),
 ('PORT_CONTAINER_TEU', 'Containers through the seaports of the country, in TEU'),
 ('VESSEL_CALLS', 'Sea-going ships calling at the ports of the country'),
 ('FNB_REVENUE', 'Food and beverage service alone, market estimate of iPOS.vn; without accommodation'),
 ('FNB_STORE_COUNT', 'Restaurants, eateries, cafes and bars at the end of the period, estimate of iPOS.vn')
) AS v(indicator_code, definition)
WHERE i.indicator_code = v.indicator_code;

COMMIT;

SELECT indicator_code, definition FROM ref.indicators
WHERE definition IS NOT NULL AND sector_codes && '{MARITIME,ECOMMERCE,FNB}' ORDER BY 1;
