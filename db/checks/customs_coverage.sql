-- Xuất khẩu và nhập khẩu theo Hải quan từ 2024: tháng nào đã có, và số có tự khớp không. Draft by Claude, 2026-12-23.
-- Chạy: psql -d mi -f db/checks/customs_coverage.sql
-- lech_nhom = tổng các nhóm trừ tổng trị giá trong tháng (015.T, 016.T); đơn vị USD, đúng thì bằng 0 hoặc vài USD do làm tròn.
-- lech_luy_ke_trieu (triệu USD) = cộng các tháng từ tháng 1 trừ số lũy kế cùng biểu; khác 0 khi Hải quan điều chỉnh
-- tháng trước, trống khi thiếu tháng. Tháng đã có số chính thức thì cột này phải gần 0.
-- loai = số tổng của tháng là chính thức hay sơ bộ (biểu "Điều chỉnh" vẫn là sơ bộ); cong_bo = ngày đăng biểu đó;
-- con_so_bo = số dòng theo nước vẫn là sơ bộ trong tháng đã có số chính thức, đúng thì bằng 0.
\pset pager off
WITH f AS (
  SELECT t.*, c.system_code, c.code, c.parent_class_id, g.code AS partner
  FROM obs.trade_flows t
  JOIN catalog.source_datasets d USING (dataset_id)
  JOIN ref.classification_codes c USING (class_id)
  JOIN ref.geographies g ON g.geo_id = t.partner_geo_id
  WHERE d.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY' AND t.flow_code IN ('X', 'M') AND t.is_latest AND t.period_start >= '2024-01-01'
),
thang AS (
  SELECT x.flow_code, x.chieu, x.bieu_nhom, x.bieu_nuoc, m::date AS m
  FROM (VALUES ('X', 'xuất', '015.T', '020.T'), ('M', 'nhập', '016.T', '021.T')) AS x(flow_code, chieu, bieu_nhom, bieu_nuoc),
       generate_series('2024-01-01'::date, date_trunc('month', now()) - interval '1 month', '1 month') AS m
),
tong AS (
  SELECT f.flow_code, f.period_start AS m, f.trade_value_usd AS v, f.is_preliminary AS so_bo, r.release_date AS ngay
  FROM f JOIN obs.dataset_releases r USING (release_id)
  WHERE partner = 'WLD' AND code = 'TOTAL' AND frequency = 'M' AND dimensions = '{}'
),
nhom AS (
  SELECT f.flow_code, f.period_start AS m, count(*) AS n, sum(f.trade_value_usd) AS v FROM f
  WHERE partner = 'WLD' AND system_code = 'VN_CUSTOMS_GOODS' AND frequency = 'M' AND dimensions = '{}'
    AND NOT EXISTS (SELECT 1 FROM f p WHERE p.class_id = f.parent_class_id AND p.partner = 'WLD' AND p.flow_code = f.flow_code
                    AND p.period_start = f.period_start AND p.frequency = 'M' AND p.dimensions = '{}')
  GROUP BY 1, 2
),
nuoc AS (
  SELECT flow_code, period_start AS m, count(DISTINCT partner) FILTER (WHERE code = 'TOTAL') AS n,
         sum(trade_value_usd) FILTER (WHERE code = 'TOTAL') AS v, count(*) FILTER (WHERE is_preliminary) AS so_bo FROM f
  WHERE partner <> 'WLD' AND frequency = 'M' AND dimensions = '{}' GROUP BY 1, 2
),
luy_ke AS (
  SELECT flow_code, date_trunc('month', period_end)::date AS m, trade_value_usd AS v FROM f
  WHERE partner = 'WLD' AND code = 'TOTAL' AND (frequency = 'Y' OR dimensions ? 'ytd_months') AND NOT dimensions ? 'ownership'
)
SELECT thang.chieu, to_char(thang.m, 'YYYY-MM') AS thang,
       round(tong.v / 1e6, 1) AS tong_trieu_usd, nhom.n AS so_nhom, nhom.v - tong.v AS lech_nhom,
       nuoc.n AS so_nuoc, round(100 * nuoc.v / tong.v, 1) AS nuoc_pct_tong,
       CASE WHEN count(tong.v) OVER w = extract(month FROM thang.m) THEN round((sum(tong.v) OVER w - luy_ke.v) / 1e6, 1) END AS lech_luy_ke_trieu,
       CASE WHEN tong.so_bo THEN 'sơ bộ' WHEN NOT tong.so_bo THEN 'chính thức' END AS loai, tong.ngay AS cong_bo,
       CASE WHEN NOT tong.so_bo THEN nuoc.so_bo END AS con_so_bo,
       concat_ws(', ', CASE WHEN tong.v IS NULL THEN 'thiếu ' || bieu_nhom END, CASE WHEN nuoc.n IS NULL THEN 'thiếu ' || bieu_nuoc END) AS ghi_chu
FROM thang LEFT JOIN tong USING (flow_code, m) LEFT JOIN nhom USING (flow_code, m)
           LEFT JOIN nuoc USING (flow_code, m) LEFT JOIN luy_ke USING (flow_code, m)
WINDOW w AS (PARTITION BY thang.flow_code, extract(year FROM thang.m) ORDER BY thang.m)
ORDER BY thang.chieu, thang.m;
