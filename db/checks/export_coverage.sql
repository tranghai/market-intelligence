-- Dữ liệu xuất khẩu 2024-2026 đang có trong database, theo dataset, năm và loại kỳ.
-- Chạy trong pgAdmin (Query Tool, database mi) hoặc: psql -d mi -f db/checks/export_coverage.sql
-- Draft by Claude, 2026-12-22.
SELECT d.dataset_code,
       extract(year FROM t.period_start)::int                     AS nam,
       t.frequency                                                 AS tan_suat,
       CASE WHEN t.dimensions ? 'ytd_months' OR t.dimensions ? 'ytd_to' THEN 'luy_ke'
            WHEN t.frequency = 'Y' THEN 'ca_nam' ELSE 'trong_ky' END AS loai,
       CASE WHEN t.dimensions ? 'ownership' THEN t.dimensions->>'ownership' ELSE '' END AS khu_vuc,
       count(*)                                                    AS so_dong,
       count(DISTINCT t.partner_geo_id)                            AS so_thi_truong,
       count(DISTINCT t.class_id)                                  AS so_mat_hang,
       string_agg(DISTINCT to_char(t.period_end, 'MM/DD'), ', ' ORDER BY to_char(t.period_end, 'MM/DD')) AS ky_ket_thuc,
       bool_or(t.is_preliminary)                                   AS co_so_bo,
       catalog.can_fetch(d.dataset_id)                             AS agent_dung_duoc
FROM obs.trade_flows t
JOIN catalog.source_datasets d ON d.dataset_id = t.dataset_id
WHERE t.is_latest AND t.flow_code IN ('X', 'M') AND t.period_start >= '2024-01-01'
GROUP BY d.dataset_id, d.dataset_code, 2, 3, 4, 5
UNION ALL
SELECT d.dataset_code || ' / ' || i.indicator_code, extract(year FROM o.period_start)::int, o.frequency,
       'chi_so', '', count(*), 1, 1, string_agg(DISTINCT to_char(o.period_end, 'MM/DD'), ', '),
       false, catalog.can_fetch(d.dataset_id)
FROM obs.indicator_observations o
JOIN catalog.source_datasets d ON d.dataset_id = o.dataset_id
JOIN ref.indicators i ON i.indicator_id = o.indicator_id
WHERE o.is_latest AND o.period_start >= '2024-01-01'
GROUP BY d.dataset_id, d.dataset_code, i.indicator_code, 2, 3
ORDER BY 1, 2, 3, 4, 5;
