-- =====================================================================
-- 0017: Customs import tables 016.T (by month and group) and 021.T (by country and group).
-- Draft by Claude, 2026-12-23. Runs after 0016. Safe to run more than once.
--
-- 1. The import groups that the export tables do not have. The import list had 54 groups until
--    February 2026 and has 57 since March 2026 (meat, cassava and toys are new; they were most
--    likely part of "Hàng hóa khác" before), so do not compare that residual group across the change.
-- 2. Four countries that only the import table lists.
-- 3. The monthly Customs dataset also reads 016.T and 021.T. Same source, same terms, same approval.
-- Import values are CIF and export values FOB, as Customs reports them.
-- =====================================================================
\set ON_ERROR_STOP 1
BEGIN;

INSERT INTO ref.classification_codes (system_code, code, name_vi, level)
SELECT 'VN_CUSTOMS_GOODS', v.code, v.name_vi, v.lvl
FROM (VALUES
 ('MEAT', 'Thịt và các sản phẩm từ thịt', 1),
 ('PORK', 'Thịt lợn và các sản phẩm từ thịt lợn', 2),
 ('DAIRY', 'Sữa và sản phẩm sữa', 1),
 ('WHEAT', 'Lúa mì', 1),
 ('MAIZE', 'Ngô', 1),
 ('SOYBEANS', 'Đậu tương', 1),
 ('TOBACCO_INPUTS', 'Nguyên phụ liệu thuốc lá', 1),
 ('LPG', 'Khí đốt hóa lỏng', 1),
 ('OTHER_PETROLEUM', 'Sản phẩm khác từ dầu mỏ', 1),
 ('PHARMA_INPUTS', 'Nguyên phụ liệu dược phẩm', 1),
 ('PHARMACEUTICALS', 'Dược phẩm', 1),
 ('COSMETICS_TOILETRIES', 'Chất thơm, mỹ phẩm và chế phẩm vệ sinh', 1),
 ('PESTICIDES', 'Thuốc trừ sâu và nguyên liệu', 1),
 ('PAPER_PRIMARY', 'Giấy các loại', 1),
 ('PAPER_PRODUCTS', 'Sản phẩm từ giấy', 1),
 ('COTTON', 'Bông các loại', 1),
 ('SCRAP_IRON_STEEL', 'Phế liệu sắt thép', 1),
 ('CARS', 'Ô tô nguyên chiếc các loại', 1),
 ('CARS_UP_TO_9_SEATS', 'Ô tô 9 chỗ ngồi trở xuống', 2),
 ('CARS_OVER_9_SEATS', 'Ô tô trên 9 chỗ ngồi', 2),
 ('TRUCKS', 'Ô tô vận tải', 2),
 ('CAR_COMPONENTS', 'Linh kiện, phụ tùng ô tô', 1),
 ('MOTORCYCLES', 'Xe máy và linh kiện, phụ tùng', 1),
 ('OTHER_TRANSPORT_EQUIPMENT', 'Phương tiện vận tải khác và phụ tùng', 1)
) AS v(code, name_vi, lvl)
ON CONFLICT (system_code, code) DO NOTHING;

UPDATE ref.classification_codes c SET parent_class_id = p.class_id, level = 2
FROM (VALUES
 ('PORK', 'MEAT'),
 ('CARS_UP_TO_9_SEATS', 'CARS'),
 ('CARS_OVER_9_SEATS', 'CARS'),
 ('TRUCKS', 'CARS')
) AS v(code, parent), ref.classification_codes p
WHERE c.system_code = 'VN_CUSTOMS_GOODS' AND c.code = v.code
  AND p.system_code = 'VN_CUSTOMS_GOODS' AND p.code = v.parent;

INSERT INTO ref.geographies (code_system, code, name_vi, admin_level, valid_from)
SELECT 'ISO3166', v.code, v.name_vi, 0, '2000-01-01'
FROM (VALUES
 ('CMR', 'Camơrun'),
 ('COG', 'Cộng hòa Công gô'),
 ('QAT', 'Quata'),
 ('TUN', 'Tuynidi')
) AS v(code, name_vi)
WHERE NOT EXISTS (SELECT 1 FROM ref.geographies g WHERE g.code_system = 'ISO3166' AND g.code = v.code);

UPDATE catalog.connector_configs c
SET config = jsonb_set(c.config, '{forms}', '["015.T", "020.T", "016.T", "021.T"]')
FROM catalog.source_datasets d
WHERE d.dataset_id = c.dataset_id AND d.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY';

COMMIT;

SELECT d.dataset_code, c.config FROM catalog.connector_configs c JOIN catalog.source_datasets d USING (dataset_id)
WHERE d.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY';
