-- =====================================================================
-- 0016: Vietnamese market and publisher names with their accents. Draft by Claude, 2026-12-23.
-- Runs after 0015. Safe to run more than once: only a name still exactly as seeded is changed.
--
-- The week 1 seed wrote the main markets without accents ("Hoa Ky", "Duc", "Y"), while the names
-- read from Customs tables have them. query_metric returns name_vi, so both kinds would show up
-- side by side in a brief.
-- =====================================================================
\set ON_ERROR_STOP 1
BEGIN;
UPDATE ref.geographies g SET name_vi = v.new_name
FROM (VALUES
 ('ISO3166', 'USA', 'Hoa Ky', 'Hoa Kỳ'), ('ISO3166', 'CHN', 'Trung Quoc', 'Trung Quốc'),
 ('ISO3166', 'JPN', 'Nhat Ban', 'Nhật Bản'), ('ISO3166', 'KOR', 'Han Quoc', 'Hàn Quốc'),
 ('ISO3166', 'DEU', 'Duc', 'Đức'), ('ISO3166', 'ITA', 'Y', 'Ý'),
 ('ISO3166', 'ESP', 'Tay Ban Nha', 'Tây Ban Nha'), ('ISO3166', 'BEL', 'Bi', 'Bỉ'),
 ('ISO3166', 'NLD', 'Ha Lan', 'Hà Lan'), ('ISO3166', 'IND', 'An Do', 'Ấn Độ'),
 ('MI_AGG', 'WLD', 'The gioi', 'Thế giới')
) AS v(code_system, code, old_name, new_name)
WHERE g.code_system = v.code_system AND g.code = v.code AND g.name_vi = v.old_name;
UPDATE catalog.data_sources SET publisher = 'Bộ Công Thương'
WHERE source_code = 'VN_MOIT' AND publisher = 'Bo Cong Thuong';
SELECT code, name_vi FROM ref.geographies
WHERE code IN ('USA', 'CHN', 'JPN', 'KOR', 'DEU', 'ITA', 'ESP', 'BEL', 'NLD', 'IND', 'WLD') ORDER BY code;
COMMIT;
