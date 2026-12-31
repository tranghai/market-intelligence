-- Xem và kiểm dữ liệu từng ngành. Mỗi câu chạy riêng được trong pgAdmin, DBeaver, VS Code; không câu nào sửa dữ liệu.
-- Cả file: psql -d mi -f db/checks/sectors.sql
-- Mọi câu chỉ lấy bản mới nhất của mỗi số (is_latest). "Câu gốc" là câu trong trang nguồn có con số đó.
-- "ước tính" = công bố khi kỳ đó chưa hết, ví dụ số cả năm 2026 đăng trong tháng 12/2026.

-- 1. TỔNG QUAN: mỗi nguồn có bao nhiêu dòng, từ ngày nào đến ngày nào, đã duyệt chưa
SELECT d.dataset_code AS "Nguồn", s.publisher AS "Đơn vị công bố", d.license_status AS "Duyệt",
       COALESCE(t.n, 0) AS "Dòng thương mại", COALESCE(o.n, 0) AS "Dòng chỉ số", COALESCE(x.n, 0) AS "Văn bản",
       LEAST(t.tu, o.tu) AS "Từ", GREATEST(t.den, o.den) AS "Đến"
FROM catalog.source_datasets d
JOIN catalog.data_sources s USING (source_id)
LEFT JOIN (SELECT dataset_id, count(*) AS n, min(period_start) AS tu, max(period_end) AS den
           FROM obs.trade_flows WHERE is_latest GROUP BY 1) t USING (dataset_id)
LEFT JOIN (SELECT dataset_id, count(*) AS n, min(period_start) AS tu, max(period_end) AS den
           FROM obs.indicator_observations WHERE is_latest GROUP BY 1) o USING (dataset_id)
LEFT JOIN (SELECT dataset_id, count(*) AS n FROM doc.documents GROUP BY 1) x USING (dataset_id)
ORDER BY COALESCE(t.n, 0) + COALESCE(o.n, 0) + COALESCE(x.n, 0) DESC, d.dataset_code;

-- 2. XUẤT NHẬP KHẨU: tổng trị giá từng tháng theo Hải quan (tỷ USD), so với cùng tháng năm trước
WITH thang AS (
  SELECT t.period_start AS thang, t.flow_code, t.trade_value_usd / 1e9 AS ty_usd, t.is_preliminary
  FROM obs.trade_flows t
  JOIN catalog.source_datasets d USING (dataset_id)
  JOIN ref.geographies g ON g.geo_id = t.partner_geo_id
  JOIN ref.classification_codes c USING (class_id)
  WHERE t.is_latest AND d.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY' AND g.code = 'WLD' AND c.code = 'TOTAL'
    AND t.frequency = 'M' AND t.dimensions = '{}'
)
SELECT to_char(a.thang, 'MM/YYYY') AS "Tháng", CASE a.flow_code WHEN 'X' THEN 'Xuất khẩu' ELSE 'Nhập khẩu' END AS "Chiều",
       round(a.ty_usd, 2) AS "Tỷ USD", round((a.ty_usd / b.ty_usd - 1) * 100, 1) AS "% so với cùng tháng năm trước",
       CASE WHEN a.is_preliminary THEN 'sơ bộ' ELSE 'chính thức' END AS "Loại số"
FROM thang a
LEFT JOIN thang b ON b.flow_code = a.flow_code AND b.thang = a.thang - interval '1 year'
WHERE a.thang >= '2025-01-01'
ORDER BY a.flow_code DESC, a.thang;

-- 3. XUẤT KHẨU: 15 nhóm hàng lớn nhất trong 11 tháng năm 2026, so với cùng kỳ (đổi 'X' thành 'M' để xem nhập khẩu)
WITH nhom AS (
  SELECT c.code, c.name_vi, extract(year FROM t.period_start) AS nam, t.trade_value_usd / 1e6 AS trieu_usd
  FROM obs.trade_flows t
  JOIN catalog.source_datasets d USING (dataset_id)
  JOIN ref.geographies g ON g.geo_id = t.partner_geo_id
  JOIN ref.classification_codes c USING (class_id)
  WHERE t.is_latest AND d.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY' AND g.code = 'WLD' AND t.flow_code = 'X'
    AND c.system_code = 'VN_CUSTOMS_GOODS' AND t.dimensions = '{"ytd_months": 11}'
)
SELECT a.code AS "Mã", a.name_vi AS "Nhóm hàng", round(a.trieu_usd, 1) AS "Triệu USD 2026",
       round(b.trieu_usd, 1) AS "Triệu USD 2025", round((a.trieu_usd / b.trieu_usd - 1) * 100, 1) AS "% thay đổi"
FROM nhom a LEFT JOIN nhom b ON b.code = a.code AND b.nam = 2025
WHERE a.nam = 2026 ORDER BY a.trieu_usd DESC LIMIT 15;

-- 4. HÀNG HẢI: container, hàng qua cảng, vận tải của Việt Nam, kèm câu gốc
SELECT i.name_vi AS "Chỉ tiêu", o.period_start AS "Từ", o.period_end AS "Đến", o.value::float8 AS "Giá trị",
       o.unit_code AS "Đơn vị", d.dataset_code AS "Nguồn",
       CASE WHEN r.release_date <= o.period_end THEN 'ước tính' ELSE '' END AS "Ghi chú", o.source_locator ->> 'quote' AS "Câu gốc"
FROM obs.indicator_observations o
JOIN ref.indicators i USING (indicator_id)
JOIN ref.geographies g USING (geo_id)
JOIN catalog.source_datasets d USING (dataset_id)
JOIN obs.dataset_releases r USING (release_id)
WHERE o.is_latest AND 'MARITIME' = ANY(i.sector_codes) AND g.code = 'VNM' AND o.period_end >= '2024-01-01'
ORDER BY i.name_vi, o.period_start, o.period_end, d.dataset_code;

-- 5. HÀNG HẢI: container của Việt Nam so với các nước ASEAN (World Bank, triệu TEU)
SELECT extract(year FROM o.period_start)::int AS "Năm",
       round(max(o.value) FILTER (WHERE g.code = 'VNM') / 1e6, 1) AS "Việt Nam",
       round(max(o.value) FILTER (WHERE g.code = 'SGP') / 1e6, 1) AS "Singapore",
       round(max(o.value) FILTER (WHERE g.code = 'MYS') / 1e6, 1) AS "Malaysia",
       round(max(o.value) FILTER (WHERE g.code = 'IDN') / 1e6, 1) AS "Indonesia",
       round(max(o.value) FILTER (WHERE g.code = 'THA') / 1e6, 1) AS "Thái Lan",
       round(max(o.value) FILTER (WHERE g.code = 'PHL') / 1e6, 1) AS "Philippines"
FROM obs.indicator_observations o
JOIN ref.indicators i USING (indicator_id)
JOIN ref.geographies g USING (geo_id)
JOIN catalog.source_datasets d USING (dataset_id)
WHERE o.is_latest AND d.dataset_code = 'WB_WDI_SECTORS' AND i.indicator_code = 'PORT_CONTAINER_TEU'
GROUP BY 1 ORDER BY 1;

-- 6. THƯƠNG MẠI ĐIỆN TỬ: doanh thu, tăng trưởng, doanh số trên sàn, kèm câu gốc. Metric và YouNet đo khác nhau, không cộng lại
SELECT i.name_vi AS "Chỉ tiêu", o.period_start AS "Từ", o.period_end AS "Đến", o.value::float8 AS "Giá trị",
       o.unit_code AS "Đơn vị", d.dataset_code AS "Nguồn",
       CASE WHEN r.release_date <= o.period_end THEN 'ước tính' ELSE '' END AS "Ghi chú", o.source_locator ->> 'quote' AS "Câu gốc"
FROM obs.indicator_observations o
JOIN ref.indicators i USING (indicator_id)
JOIN ref.geographies g USING (geo_id)
JOIN catalog.source_datasets d USING (dataset_id)
JOIN obs.dataset_releases r USING (release_id)
WHERE o.is_latest AND 'ECOMMERCE' = ANY(i.sector_codes) AND g.code = 'VNM' AND o.period_end >= '2024-01-01'
  AND i.indicator_code NOT LIKE 'RETAIL_SERVICES%'
ORDER BY i.name_vi, o.period_start, o.period_end, d.dataset_code;

-- 7. F&B: doanh thu ăn uống, lưu trú, số cửa hàng, kèm câu gốc
SELECT i.name_vi AS "Chỉ tiêu", o.period_start AS "Từ", o.period_end AS "Đến", o.value::float8 AS "Giá trị",
       o.unit_code AS "Đơn vị", d.dataset_code AS "Nguồn",
       CASE WHEN r.release_date <= o.period_end THEN 'ước tính' ELSE '' END AS "Ghi chú", o.source_locator ->> 'quote' AS "Câu gốc"
FROM obs.indicator_observations o
JOIN ref.indicators i USING (indicator_id)
JOIN catalog.source_datasets d USING (dataset_id)
JOIN obs.dataset_releases r USING (release_id)
WHERE o.is_latest AND 'FNB' = ANY(i.sector_codes) AND i.indicator_code NOT LIKE 'RETAIL_SERVICES%'
ORDER BY i.name_vi, o.period_start, o.period_end, d.dataset_code;

-- 8. BÁN LẺ VÀ VẬN TẢI từng tháng (Cục Thống kê). Ô trống là báo cáo tháng đó không ghi số
SELECT to_char(o.period_start, 'MM/YYYY') AS "Tháng",
       round(max(o.value) FILTER (WHERE i.indicator_code = 'RETAIL_SERVICES_REVENUE') / 1000, 1) AS "Bán lẻ, dịch vụ (nghìn tỷ đồng)",
       round(max(o.value) FILTER (WHERE i.indicator_code = 'RETAIL_SERVICES_GROWTH'), 1) AS "% so với cùng kỳ",
       round(max(o.value) FILTER (WHERE i.indicator_code = 'FREIGHT_TONNES') / 1e6, 1) AS "Vận tải (triệu tấn)"
FROM obs.indicator_observations o
JOIN ref.indicators i USING (indicator_id)
JOIN catalog.source_datasets d USING (dataset_id)
WHERE o.is_latest AND d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY'
  AND date_trunc('month', o.period_start) = date_trunc('month', o.period_end)
GROUP BY o.period_start ORDER BY o.period_start;

-- 9. VĂN BẢN: mỗi văn bản, hiệu lực, số đoạn. Muốn đếm thẳng trong Qdrant: python -m mi check-documents --folder data/docs/fta
SELECT d.title AS "Văn bản", d.doc_number AS "Số hiệu", l.agreement AS "Hiệp định", l.effective_from AS "Hiệu lực từ",
       v.page_count AS "Số trang", count(c.chunk_id) AS "Số đoạn", count(c.indexed_at) AS "Đã đánh chỉ mục",
       a.source_url AS "Nguồn"
FROM doc.documents d
JOIN doc.document_versions v ON v.document_id = d.document_id AND v.is_current
JOIN ingest.raw_assets a USING (raw_asset_id)
LEFT JOIN doc.document_chunks c USING (version_id)
LEFT JOIN doc.legal_register l ON l.doc_number = d.doc_number
GROUP BY d.document_id, l.doc_number, v.version_id, a.raw_asset_id
ORDER BY d.title;

-- 10. TRA NGƯỢC một con số: thay mã chỉ tiêu và ngày để xem số đó từ trang nào, tải lúc nào
SELECT i.indicator_code AS "Mã", o.period_start AS "Từ", o.period_end AS "Đến", o.value::float8 AS "Giá trị",
       o.source_locator ->> 'quote' AS "Câu gốc", a.source_url AS "Trang nguồn", a.fetched_at AS "Tải lúc"
FROM obs.indicator_observations o
JOIN ref.indicators i USING (indicator_id)
JOIN ingest.raw_assets a USING (raw_asset_id)
WHERE o.is_latest AND i.indicator_code = 'PORT_CONTAINER_TEU' AND o.period_end = '2026-11-30';
