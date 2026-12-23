-- Dữ liệu xuất khẩu và nhập khẩu 2024-2026 đang có trong database, theo dataset, chiều, năm và loại kỳ.
-- chieu nhìn từ phía Việt Nam; "đối tác báo" là số do nước đối tác ghi nhận.
-- Chạy trong pgAdmin (Query Tool, database mi) hoặc: psql -d mi -f db/checks/trade_coverage.sql
-- Draft by Claude, 2026-12-22.
SELECT d.dataset_code,
       CASE WHEN rg.code = 'VNM' THEN CASE t.flow_code WHEN 'X' THEN 'xuất' ELSE 'nhập' END
            ELSE CASE t.flow_code WHEN 'M' THEN 'xuất, đối tác báo' ELSE 'nhập, đối tác báo' END END AS chieu,
       extract(year FROM t.period_start)::int                     AS nam,
       t.frequency                                                 AS tan_suat,
       CASE WHEN t.dimensions ? 'ytd_months' OR t.dimensions ? 'ytd_to' THEN 'luy_ke'
            WHEN t.frequency = 'Y' THEN 'ca_nam' ELSE 'trong_ky' END AS loai,
       CASE WHEN t.dimensions ? 'ownership' THEN t.dimensions->>'ownership' ELSE '' END AS khu_vuc,
       count(*)                                                    AS so_dong,
       count(DISTINCT CASE WHEN rg.code = 'VNM' THEN t.partner_geo_id ELSE t.reporter_geo_id END) AS so_thi_truong,
       count(DISTINCT t.class_id)                                  AS so_mat_hang,
       string_agg(DISTINCT to_char(t.period_end, 'MM/DD'), ', ' ORDER BY to_char(t.period_end, 'MM/DD')) AS ky_ket_thuc,
       bool_or(t.is_preliminary)                                   AS co_so_bo,
       catalog.can_fetch(d.dataset_id)                             AS agent_dung_duoc
FROM obs.trade_flows t
JOIN catalog.source_datasets d ON d.dataset_id = t.dataset_id
JOIN ref.geographies rg ON rg.geo_id = t.reporter_geo_id
WHERE t.is_latest AND t.flow_code IN ('X', 'M') AND t.period_start >= '2024-01-01'
GROUP BY d.dataset_id, d.dataset_code, 2, 3, 4, 5, 6
UNION ALL
SELECT d.dataset_code || ' / ' || i.indicator_code, '', extract(year FROM o.period_start)::int, o.frequency,
       'chi_so', '', count(*), 1, 1, string_agg(DISTINCT to_char(o.period_end, 'MM/DD'), ', '),
       false, catalog.can_fetch(d.dataset_id)
FROM obs.indicator_observations o
JOIN catalog.source_datasets d ON d.dataset_id = o.dataset_id
JOIN ref.indicators i ON i.indicator_id = o.indicator_id
WHERE o.is_latest AND o.period_start >= '2024-01-01'
GROUP BY d.dataset_id, d.dataset_code, i.indicator_code, 3, 4
ORDER BY 1, 2, 3, 4, 5, 6;
