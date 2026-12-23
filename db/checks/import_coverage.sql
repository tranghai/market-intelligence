-- Nhập khẩu theo Hải quan từ 2024: tháng nào đã có, và số có tự khớp không. Draft by Claude, 2026-12-23.
-- Chạy: psql -d mi -f db/checks/import_coverage.sql
-- lech_nhom  = tổng các nhóm trừ tổng trị giá trong tháng (016.T); đơn vị USD, đúng thì bằng 0 hoặc vài USD do làm tròn.
-- lech_luy_ke_trieu (triệu USD) = cộng các tháng từ tháng 1 trừ số lũy kế cùng biểu; khác 0 khi Hải quan điều chỉnh tháng trước, trống khi thiếu tháng.
\pset pager off
WITH f AS (
  SELECT t.*, c.system_code, c.code, c.parent_class_id, g.code AS partner
  FROM obs.trade_flows t
  JOIN catalog.source_datasets d USING (dataset_id)
  JOIN ref.classification_codes c USING (class_id)
  JOIN ref.geographies g ON g.geo_id = t.partner_geo_id
  WHERE d.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY' AND t.flow_code = 'M' AND t.is_latest AND t.period_start >= '2024-01-01'
),
thang AS (
  SELECT generate_series('2024-01-01'::date, '2026-11-01'::date, '1 month')::date AS m
),
tong AS (
  SELECT period_start AS m, trade_value_usd AS v FROM f
  WHERE partner = 'WLD' AND code = 'TOTAL' AND frequency = 'M' AND dimensions = '{}'
),
nhom AS (
  SELECT f.period_start AS m, count(*) AS n, sum(f.trade_value_usd) AS v FROM f
  WHERE partner = 'WLD' AND system_code = 'VN_CUSTOMS_GOODS' AND frequency = 'M' AND dimensions = '{}'
    AND NOT EXISTS (SELECT 1 FROM f p WHERE p.class_id = f.parent_class_id AND p.partner = 'WLD'
                    AND p.period_start = f.period_start AND p.frequency = 'M' AND p.dimensions = '{}')
  GROUP BY 1
),
nuoc AS (
  SELECT period_start AS m, count(DISTINCT partner) AS n, sum(trade_value_usd) AS v, bool_and(is_preliminary) AS so_bo FROM f
  WHERE partner <> 'WLD' AND code = 'TOTAL' AND frequency = 'M' AND dimensions = '{}' GROUP BY 1
),
luy_ke AS (
  SELECT date_trunc('month', period_end)::date AS m, trade_value_usd AS v FROM f
  WHERE partner = 'WLD' AND code = 'TOTAL' AND (frequency = 'Y' OR dimensions ? 'ytd_months') AND NOT dimensions ? 'ownership'
)
SELECT to_char(thang.m, 'YYYY-MM') AS thang,
       round(tong.v / 1e6, 1) AS tong_trieu_usd, nhom.n AS so_nhom, nhom.v - tong.v AS lech_nhom,
       nuoc.n AS so_nuoc, round(100 * nuoc.v / tong.v, 1) AS nuoc_pct_tong,
       CASE WHEN count(tong.v) OVER w = extract(month FROM thang.m) THEN round((sum(tong.v) OVER w - luy_ke.v) / 1e6, 1) END AS lech_luy_ke_trieu,
       concat_ws(', ', CASE WHEN tong.v IS NULL THEN 'thiếu 016.T' END, CASE WHEN nuoc.n IS NULL THEN 'thiếu 021.T' END) AS ghi_chu
FROM thang LEFT JOIN tong USING (m) LEFT JOIN nhom USING (m) LEFT JOIN nuoc USING (m) LEFT JOIN luy_ke USING (m)
WINDOW w AS (PARTITION BY extract(year FROM thang.m) ORDER BY thang.m)
ORDER BY thang.m;
