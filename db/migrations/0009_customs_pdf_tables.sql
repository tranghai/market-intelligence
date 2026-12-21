-- =====================================================================
-- 0009: Customs statistics tables read from their PDF files. Draft by Claude, 2026-12-21.
-- Runs after 0008. Safe to run more than once, and safe on a database that already has
-- data: it adds codes and countries and changes registry rows for the two Customs datasets.
--
-- Checked against five real tables on 2026-12-21 (013.K for 2/2026 and 3/2026, 015.T for
-- 4/2026, 020.T for 12/2023 preliminary and 12/2025 official): every value the export
-- baseline took from 020.T by hand (379 numbers) matched what the connector reads.
--
-- 1. Every main commodity group Customs printed in those tables, as VN_CUSTOMS_GOODS codes.
--    From March 2026 Customs splits "Kim loại thường khác và sản phẩm" into "Kim loại thường
--    khác" and "Sản phẩm từ kim loại thường khác" and adds six groups; old and new names keep
--    separate codes, so compare 2026 with 2025 for metals only through the sum of the two.
--    Indented items ("- Sắn", "- Sản phẩm gỗ" ...) are level 2 under their group.
-- 2. The countries and territories in 020.T, as ISO 3166 rows (names as Customs prints them).
-- 3. The datasets: tables are PDF files on files.customs.gov.vn; the connector reads 015.T and
--    020.T for the monthly set and 013.K for the half-month set.
-- 4. The half-month set gets the same two checks as the monthly set.
-- =====================================================================
\set ON_ERROR_STOP 1
BEGIN;

INSERT INTO ref.classification_codes (system_code, code, name_vi, level)
SELECT 'VN_CUSTOMS_GOODS', v.code, v.name_vi, v.lvl
FROM (VALUES
 ('SEAFOOD', 'Hàng thủy sản', 1),
 ('FRUIT_VEG', 'Hàng rau quả', 1),
 ('CASHEW', 'Hạt điều', 1),
 ('COFFEE', 'Cà phê', 1),
 ('TEA', 'Chè', 1),
 ('PEPPER', 'Hạt tiêu', 1),
 ('CINNAMON', 'Quế và hoa quế', 1),
 ('RICE', 'Gạo', 1),
 ('CASSAVA_PRODUCTS', 'Sắn và các sản phẩm từ sắn', 1),
 ('CASSAVA', 'Sắn', 2),
 ('ANIMAL_VEG_OILS', 'Dầu mỡ động thực vật', 1),
 ('CONFECTIONERY_CEREALS', 'Bánh kẹo và các sản phẩm từ ngũ cốc', 1),
 ('ANIMAL_FEED', 'Thức ăn gia súc và nguyên liệu', 1),
 ('OTHER_FOOD_PREPARATIONS', 'Chế phẩm thực phẩm khác', 1),
 ('ORES_MINERALS', 'Quặng và khoáng sản khác', 1),
 ('CLINKER_CEMENT', 'Clanhke và xi măng', 1),
 ('COAL', 'Than các loại', 1),
 ('CRUDE_OIL', 'Dầu thô', 1),
 ('PETROLEUM_PRODUCTS', 'Xăng dầu các loại', 1),
 ('CHEMICALS', 'Hóa chất', 1),
 ('CHEMICAL_PRODUCTS', 'Sản phẩm hóa chất', 1),
 ('FERTILIZERS', 'Phân bón các loại', 1),
 ('PLASTICS_PRIMARY', 'Chất dẻo nguyên liệu', 1),
 ('PLASTIC_PRODUCTS', 'Sản phẩm từ chất dẻo', 1),
 ('RUBBER', 'Cao su', 1),
 ('RUBBER_PRODUCTS', 'Sản phẩm từ cao su', 1),
 ('BAGS_HATS_UMBRELLAS', 'Túi xách, ví, vali, mũ, ô, dù', 1),
 ('RATTAN_BAMBOO_CARPETS', 'Sản phẩm mây, tre, cói và thảm', 1),
 ('WOOD', 'Gỗ và sản phẩm gỗ', 1),
 ('WOOD_PRODUCTS', 'Sản phẩm gỗ', 2),
 ('PAPER', 'Giấy và các sản phẩm từ giấy', 1),
 ('YARN_FIBRES', 'Xơ, sợi dệt các loại', 1),
 ('TEXTILES', 'Hàng dệt, may', 1),
 ('FABRICS', 'Vải các loại', 2),
 ('TECHNICAL_FABRICS', 'Vải mành, vải kỹ thuật khác', 1),
 ('FOOTWEAR', 'Giày dép các loại', 1),
 ('TEXTILE_LEATHER_INPUTS', 'Nguyên phụ liệu dệt, may, da, giày', 1),
 ('OTHER_MADE_UP_TEXTILES', 'Sản phẩm dệt đã hoàn thiện khác', 1),
 ('CERAMICS', 'Sản phẩm gốm, sứ', 1),
 ('GLASS', 'Thủy tinh và các sản phẩm từ thủy tinh', 1),
 ('PRECIOUS_STONES_METALS', 'Đá quý, kim loại quý và sản phẩm', 1),
 ('IRON_STEEL', 'Sắt thép các loại', 1),
 ('IRON_STEEL_PRODUCTS', 'Sản phẩm từ sắt thép', 1),
 ('BASE_METALS_AND_PRODUCTS', 'Kim loại thường khác và sản phẩm', 1),
 ('BASE_METALS', 'Kim loại thường khác', 1),
 ('COPPER', 'Đồng', 2),
 ('BASE_METAL_PRODUCTS', 'Sản phẩm từ kim loại thường khác', 1),
 ('ELECTRONICS', 'Máy vi tính, sản phẩm điện tử và linh kiện', 1),
 ('HOUSEHOLD_ELECTRICAL', 'Hàng điện gia dụng và linh kiện', 1),
 ('PHONES', 'Điện thoại các loại và linh kiện', 1),
 ('CAMERAS', 'Máy ảnh, máy quay phim và linh kiện', 1),
 ('MACHINERY', 'Máy móc, thiết bị, dụng cụ phụ tùng khác', 1),
 ('WIRES_CABLES', 'Dây điện và dây cáp điện', 1),
 ('TRANSPORT_EQUIPMENT', 'Phương tiện vận tải và phụ tùng', 1),
 ('SHIPS', 'Tàu thuyền các loại', 2),
 ('AUTO_PARTS', 'Phụ tùng ô tô', 2),
 ('NON_WOOD_FURNITURE', 'Sản phẩm nội thất từ chất liệu khác gỗ', 1),
 ('TOYS_SPORTS', 'Đồ chơi, dụng cụ thể thao và bộ phận', 1),
 ('OTHER_GOODS', 'Hàng hóa khác', 1)
) AS v(code, name_vi, lvl)
ON CONFLICT (system_code, code) DO NOTHING;

UPDATE ref.classification_codes c SET parent_class_id = p.class_id, level = 2
FROM (VALUES
 ('CASSAVA', 'CASSAVA_PRODUCTS'),
 ('WOOD_PRODUCTS', 'WOOD'),
 ('FABRICS', 'TEXTILES'),
 ('COPPER', 'BASE_METALS'),
 ('SHIPS', 'TRANSPORT_EQUIPMENT'),
 ('AUTO_PARTS', 'TRANSPORT_EQUIPMENT')
) AS v(code, parent), ref.classification_codes p
WHERE c.system_code = 'VN_CUSTOMS_GOODS' AND c.code = v.code
  AND p.system_code = 'VN_CUSTOMS_GOODS' AND p.code = v.parent;

INSERT INTO ref.geographies (code_system, code, name_vi, admin_level, valid_from)
SELECT 'ISO3166', v.code, v.name_vi, 0, '2000-01-01'
FROM (VALUES
 ('AGO', 'Ănggôla'),
 ('ARE', 'Tiểu Vương Quốc Arập Thống Nhất'),
 ('ARG', 'Áchentina'),
 ('ARM', 'Acmenia'),
 ('AUS', 'Ôxtrâylia'),
 ('AUT', 'Áo'),
 ('BEL', 'Bỉ'),
 ('BGD', 'Bănglađét'),
 ('BGR', 'Bungari'),
 ('BLR', 'Bêlarut'),
 ('BRA', 'Braxin'),
 ('BRN', 'Brunây'),
 ('CAN', 'Canađa'),
 ('CHE', 'Thụy Sỹ'),
 ('CHL', 'Chi Lê'),
 ('CHN', 'Trung Quốc'),
 ('CIV', 'Bờ Biển Ngà'),
 ('COL', 'Côlômbia'),
 ('CYP', 'Síp'),
 ('CZE', 'Séc'),
 ('DEU', 'Đức'),
 ('DNK', 'Đan Mạch'),
 ('DZA', 'Angiêri'),
 ('EGY', 'Ai Cập'),
 ('ESP', 'Tây Ban Nha'),
 ('EST', 'Extônia'),
 ('FIN', 'Phần Lan'),
 ('FRA', 'Pháp'),
 ('GBR', 'Anh'),
 ('GHA', 'Gana'),
 ('GRC', 'Hy Lạp'),
 ('HKG', 'Hồng Kông'),
 ('HRV', 'Crôatia'),
 ('HUN', 'Hungari'),
 ('IDN', 'Inđônêxia'),
 ('IND', 'Ấn Độ'),
 ('IRL', 'Ailen'),
 ('IRQ', 'Irắc'),
 ('ISL', 'Aixơlen'),
 ('ISR', 'Israen'),
 ('ITA', 'Italia'),
 ('JPN', 'Nhật Bản'),
 ('KAZ', 'Cadắcxtan'),
 ('KEN', 'Kênia'),
 ('KGZ', 'Kiecgikistan'),
 ('KHM', 'Campuchia'),
 ('KOR', 'Hàn Quốc'),
 ('KWT', 'Côoét'),
 ('LAO', 'Lào'),
 ('LKA', 'Srilanca'),
 ('LTU', 'Lítva'),
 ('LUX', 'Lúcxămbua'),
 ('LVA', 'Latvia'),
 ('MEX', 'Mê Hi Cô'),
 ('MLT', 'Manta'),
 ('MMR', 'Mianma'),
 ('MOZ', 'Môdămbíc'),
 ('MYS', 'Malaixia'),
 ('NGA', 'Nigiêria'),
 ('NLD', 'Hà Lan'),
 ('NOR', 'Nauy'),
 ('NZL', 'Niuzilân'),
 ('PAK', 'Pakixtan'),
 ('PAN', 'Panama'),
 ('PER', 'Pêru'),
 ('PHL', 'Philippin'),
 ('POL', 'Ba Lan'),
 ('PRT', 'Bồ Đào Nha'),
 ('ROU', 'Rumani'),
 ('RUS', 'Nga'),
 ('SAU', 'Arập Xêút'),
 ('SEN', 'Xênêgan'),
 ('SGP', 'Singapo'),
 ('SVK', 'Xlôvakia'),
 ('SVN', 'Xlôvenhia'),
 ('SWE', 'Thụy Điển'),
 ('TGO', 'Tôgô'),
 ('THA', 'Thái Lan'),
 ('TLS', 'Đông Timo'),
 ('TUR', 'Thổ Nhĩ Kỳ'),
 ('TWN', 'Đài Loan'),
 ('TZA', 'Tanzania'),
 ('UKR', 'Ucraina'),
 ('USA', 'Hoa Kỳ'),
 ('ZAF', 'Nam Phi')
) AS v(code, name_vi)
WHERE NOT EXISTS (SELECT 1 FROM ref.geographies g WHERE g.code_system = 'ISO3166' AND g.code = v.code);

UPDATE catalog.source_datasets
SET endpoint = 'https://files.customs.gov.vn/CustomsCMS/TONG_CUC/ (PDF tables listed on www.customs.gov.vn)'
WHERE dataset_code IN ('VN_CUSTOMS_TRADE_MONTHLY', 'VN_CUSTOMS_TRADE_HALFMONTH');

UPDATE catalog.access_policies p
SET allow_domains = ARRAY['www.customs.gov.vn', 'customs.gov.vn', 'files.customs.gov.vn']
FROM catalog.source_datasets d
WHERE d.dataset_id = p.dataset_id AND d.dataset_code IN ('VN_CUSTOMS_TRADE_MONTHLY', 'VN_CUSTOMS_TRADE_HALFMONTH');

UPDATE catalog.connector_configs c
SET connector_class = 'mi.connectors.customs:CustomsPdfConnector',
    config = CASE d.dataset_code WHEN 'VN_CUSTOMS_TRADE_MONTHLY' THEN '{"forms": ["015.T", "020.T"]}'::jsonb
                                 ELSE '{"forms": ["013.K"]}'::jsonb END
FROM catalog.source_datasets d
WHERE d.dataset_id = c.dataset_id AND d.dataset_code IN ('VN_CUSTOMS_TRADE_MONTHLY', 'VN_CUSTOMS_TRADE_HALFMONTH');

INSERT INTO catalog.dq_rules (dataset_id, check_code, severity, params, description)
SELECT d.dataset_id, v.check_code, v.severity::ingest.dq_outcome, v.params::jsonb, v.description
FROM catalog.source_datasets d
CROSS JOIN (VALUES
 ('groups_le_total', 'warn', '{"tolerance_pct":0.5}', 'Sum of listed groups does not exceed the national total'),
 ('unmapped_group',  'fail', '{}',                    'Every commodity group maps to VN_CUSTOMS_GOODS')
) AS v(check_code, severity, params, description)
WHERE d.dataset_code = 'VN_CUSTOMS_TRADE_HALFMONTH'
ON CONFLICT DO NOTHING;

COMMIT;

SELECT d.dataset_code, c.connector_class, c.config, p.allow_domains
FROM catalog.connector_configs c
JOIN catalog.source_datasets d USING (dataset_id)
JOIN catalog.access_policies p USING (dataset_id)
WHERE d.dataset_code IN ('VN_CUSTOMS_TRADE_MONTHLY', 'VN_CUSTOMS_TRADE_HALFMONTH') ORDER BY 1;
SELECT count(*) AS customs_groups FROM ref.classification_codes WHERE system_code = 'VN_CUSTOMS_GOODS';
