-- =====================================================================
-- 0023: Which indicator is the published growth of which.
-- Draft by Claude, 2026-12-31. Runs after 0022. Safe to run more than once, and safe on a database that has data.
--
-- "34,03 million TEU, up 8%" is loaded as two indicators. Agents show them as one figure, and never calculate the
-- growth themselves: the agencies revise the base year without publishing it again.
-- =====================================================================
\set ON_ERROR_STOP 1
BEGIN;

ALTER TABLE ref.indicators ADD COLUMN IF NOT EXISTS growth_of text UNIQUE REFERENCES ref.indicators(indicator_code);
COMMENT ON COLUMN ref.indicators.growth_of IS
  'For a published growth in percent on the same period a year earlier: the indicator it is the growth of';

UPDATE ref.indicators i SET growth_of = v.growth_of
FROM (VALUES
 ('PORT_CARGO_GROWTH', 'PORT_CARGO_TONNES'),
 ('PORT_CONTAINER_GROWTH', 'PORT_CONTAINER_TEU'),
 ('ALL_PORTS_CARGO_GROWTH', 'ALL_PORTS_CARGO_TONNES'),
 ('INLAND_PORT_CARGO_GROWTH', 'INLAND_PORT_CARGO_TONNES'),
 ('RETAIL_SERVICES_GROWTH', 'RETAIL_SERVICES_REVENUE'),
 ('RETAIL_GOODS_GROWTH', 'RETAIL_GOODS_REVENUE'),
 ('LODGING_FOOD_GROWTH', 'LODGING_FOOD_REVENUE'),
 ('ECOM_B2C_GROWTH', 'ECOM_B2C_REVENUE'),
 ('ECOM_PLATFORM_GROWTH', 'ECOM_PLATFORM_SALES'),
 ('FNB_REVENUE_GROWTH', 'FNB_REVENUE')
) AS v(indicator_code, growth_of)
WHERE i.indicator_code = v.indicator_code;

COMMIT;

SELECT indicator_code, growth_of FROM ref.indicators WHERE growth_of IS NOT NULL ORDER BY 1;
