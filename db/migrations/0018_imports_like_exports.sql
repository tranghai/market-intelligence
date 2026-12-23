-- =====================================================================
-- 0018: imports are taken in the same way as exports, in every trade dataset.
-- Draft by Claude, 2026-12-23. Runs after 0017. Safe to run more than once.
--
-- 1. HS codes: every chapter (01 to 97, and 99 for unclassified goods) and the main import headings. With all chapters, a
--    country's chapters can be added up and compared with its total.
-- 2. Both UN Comtrade datasets ask for both flows with one code list. The flow is the reporter's:
--      UNCOMTRADE_VN_REPORTED     X = Viet Nam's exports, M = Viet Nam's imports
--      UNCOMTRADE_PARTNER_MIRROR  M = what a partner bought from Viet Nam, X = what it sold to Viet Nam
--    Main suppliers join the partner lists (Taiwan, Thailand, Indonesia, Malaysia, Singapore and others).
--    About 200 codes a call: COMTRADE_API_KEY is needed, as it has been since 0013.
-- 3. The half-month Customs dataset also reads 014.K, the import twin of 013.K.
-- 4. What each dataset may be compared with, for imports.
-- =====================================================================
\set ON_ERROR_STOP 1
BEGIN;

-- 1. Names already in ref.classification_codes stay; codes that had none get one.
INSERT INTO ref.classification_codes AS c (system_code, code, name_vi, level)
SELECT 'HS2022', v.code, v.name_vi, v.lvl
FROM (VALUES
 ('01', 'Động vật sống', 1),
 ('02', 'Thịt và phụ phẩm dạng thịt ăn được', 1),
 ('03', 'Cá, động vật giáp xác, động vật thân mềm', 1),
 ('04', 'Sữa và sản phẩm sữa; trứng; mật ong', 1),
 ('05', 'Sản phẩm khác từ động vật', 1),
 ('06', 'Cây sống; hoa cắt cành', 1),
 ('07', 'Rau và một số loại củ, thân củ, rễ ăn được', 1),
 ('08', 'Quả và quả hạch ăn được', 1),
 ('09', 'Cà phê, chè và các loại gia vị', 1),
 ('10', 'Ngũ cốc', 1),
 ('11', 'Sản phẩm xay xát; malt; tinh bột', 1),
 ('12', 'Hạt và quả có dầu; cây làm thuốc; rơm, cỏ khô', 1),
 ('13', 'Nhựa cánh kiến đỏ; gôm, nhựa cây', 1),
 ('14', 'Vật liệu thực vật dùng để tết bện', 1),
 ('15', 'Dầu mỡ động vật, thực vật', 1),
 ('16', 'Chế phẩm từ thịt, cá, động vật giáp xác', 1),
 ('17', 'Đường và kẹo đường', 1),
 ('18', 'Ca cao và chế phẩm từ ca cao', 1),
 ('19', 'Chế phẩm từ ngũ cốc, bột, tinh bột, sữa; bánh', 1),
 ('20', 'Chế phẩm từ rau, quả', 1),
 ('21', 'Chế phẩm ăn được khác', 1),
 ('22', 'Đồ uống, rượu và giấm', 1),
 ('23', 'Phế liệu ngành thực phẩm; thức ăn gia súc', 1),
 ('24', 'Thuốc lá và nguyên liệu thay thế', 1),
 ('25', 'Muối; lưu huỳnh; đất, đá; thạch cao, vôi, xi măng', 1),
 ('26', 'Quặng, xỉ và tro', 1),
 ('27', 'Nhiên liệu khoáng, dầu khoáng và sản phẩm chưng cất', 1),
 ('28', 'Hóa chất vô cơ', 1),
 ('29', 'Hóa chất hữu cơ', 1),
 ('30', 'Dược phẩm', 1),
 ('31', 'Phân bón', 1),
 ('32', 'Chất nhuộm, sơn, vecni, mực', 1),
 ('33', 'Tinh dầu; nước hoa, mỹ phẩm', 1),
 ('34', 'Xà phòng, chất tẩy rửa, sáp, nến', 1),
 ('35', 'Chất chứa albumin; tinh bột biến tính; keo; enzym', 1),
 ('36', 'Chất nổ; pháo hoa; diêm; chất dễ cháy', 1),
 ('37', 'Vật liệu ảnh hoặc điện ảnh', 1),
 ('38', 'Sản phẩm hóa chất khác', 1),
 ('39', 'Plastic và sản phẩm bằng plastic', 1),
 ('40', 'Cao su và sản phẩm bằng cao su', 1),
 ('41', 'Da sống và da thuộc', 1),
 ('42', 'Sản phẩm bằng da thuộc; túi xách, va li', 1),
 ('43', 'Da lông và sản phẩm', 1),
 ('44', 'Gỗ và sản phẩm bằng gỗ', 1),
 ('45', 'Lie và sản phẩm bằng lie', 1),
 ('46', 'Sản phẩm tết bện, mây tre', 1),
 ('47', 'Bột giấy; giấy thu hồi', 1),
 ('48', 'Giấy, bìa và sản phẩm', 1),
 ('49', 'Sách, báo, tranh ảnh in', 1),
 ('50', 'Tơ tằm', 1),
 ('51', 'Lông cừu, lông động vật', 1),
 ('52', 'Bông', 1),
 ('53', 'Xơ dệt gốc thực vật khác', 1),
 ('54', 'Sợi filament nhân tạo', 1),
 ('55', 'Xơ staple nhân tạo', 1),
 ('56', 'Mền xơ, sản phẩm không dệt; dây thừng, lưới', 1),
 ('57', 'Thảm trải sàn', 1),
 ('58', 'Vải dệt thoi đặc biệt; ren; hàng thêu', 1),
 ('59', 'Vải đã ngâm tẩm, tráng phủ; vải kỹ thuật', 1),
 ('60', 'Vải dệt kim hoặc móc', 1),
 ('61', 'Quần áo dệt kim hoặc móc', 1),
 ('62', 'Quần áo không dệt kim hoặc móc', 1),
 ('63', 'Hàng dệt đã hoàn thiện khác; quần áo cũ', 1),
 ('64', 'Giày dép và bộ phận', 1),
 ('65', 'Mũ, nón và bộ phận', 1),
 ('66', 'Ô, dù, gậy, roi', 1),
 ('67', 'Lông vũ chế biến; hoa nhân tạo; sản phẩm từ tóc', 1),
 ('68', 'Sản phẩm bằng đá, thạch cao, xi măng', 1),
 ('69', 'Đồ gốm, sứ', 1),
 ('70', 'Thủy tinh và sản phẩm bằng thủy tinh', 1),
 ('71', 'Ngọc trai, đá quý, kim loại quý; trang sức', 1),
 ('72', 'Sắt và thép', 1),
 ('73', 'Sản phẩm bằng sắt hoặc thép', 1),
 ('74', 'Đồng và sản phẩm bằng đồng', 1),
 ('75', 'Niken và sản phẩm bằng niken', 1),
 ('76', 'Nhôm và sản phẩm bằng nhôm', 1),
 ('78', 'Chì và sản phẩm bằng chì', 1),
 ('79', 'Kẽm và sản phẩm bằng kẽm', 1),
 ('80', 'Thiếc và sản phẩm bằng thiếc', 1),
 ('81', 'Kim loại cơ bản khác; gốm kim loại', 1),
 ('82', 'Dụng cụ, dao kéo bằng kim loại cơ bản', 1),
 ('83', 'Hàng tạp hóa bằng kim loại cơ bản', 1),
 ('84', 'Máy và thiết bị cơ khí; bộ phận', 1),
 ('85', 'Máy điện và thiết bị điện; bộ phận', 1),
 ('86', 'Đầu máy, toa xe; thiết bị đường sắt', 1),
 ('87', 'Xe cộ trừ phương tiện chạy trên đường sắt; bộ phận', 1),
 ('88', 'Phương tiện bay, tàu vũ trụ', 1),
 ('89', 'Tàu thủy, thuyền và kết cấu nổi', 1),
 ('90', 'Dụng cụ quang học, đo lường, y tế', 1),
 ('91', 'Đồng hồ', 1),
 ('92', 'Nhạc cụ', 1),
 ('93', 'Vũ khí và đạn dược', 1),
 ('94', 'Đồ nội thất; giường, đệm; đèn', 1),
 ('95', 'Đồ chơi, thiết bị trò chơi và thể thao', 1),
 ('96', 'Mặt hàng tạp hóa khác', 1),
 ('97', 'Tác phẩm nghệ thuật, đồ sưu tầm, đồ cổ', 1),
 ('99', 'Hàng hóa không phân loại theo chương', 1),
 ('1001', 'Lúa mì và meslin', 2),
 ('1005', 'Ngô', 2),
 ('1201', 'Đậu tương', 2),
 ('2304', 'Khô dầu đậu tương', 2),
 ('2601', 'Quặng sắt', 2),
 ('2701', 'Than đá', 2),
 ('2709', 'Dầu thô', 2),
 ('2710', 'Xăng dầu, dầu mỏ đã chế biến', 2),
 ('2711', 'Khí dầu mỏ', 2),
 ('3004', 'Thuốc đã đóng gói', 2),
 ('3901', 'Polyme etylen, dạng nguyên sinh', 2),
 ('3902', 'Polyme propylen, dạng nguyên sinh', 2),
 ('5201', 'Xơ bông chưa chải', 2),
 ('7204', 'Phế liệu sắt thép', 2),
 ('7403', 'Đồng tinh luyện', 2),
 ('8473', 'Bộ phận máy tính, máy văn phòng', 2),
 ('8524', 'Mô-đun màn hình dẹt', 2),
 ('8529', 'Bộ phận thiết bị thu phát, màn hình', 2),
 ('8534', 'Mạch in', 2),
 ('8541', 'Thiết bị bán dẫn; pin mặt trời', 2),
 ('8703', 'Ô tô chở người', 2),
 ('8704', 'Ô tô chở hàng', 2),
 ('8708', 'Bộ phận và phụ kiện ô tô', 2)
) AS v(code, name_vi, lvl)
ON CONFLICT (system_code, code) DO UPDATE SET name_vi = EXCLUDED.name_vi WHERE c.name_vi IS NULL;

UPDATE ref.classification_codes c SET parent_class_id = p.class_id
FROM ref.classification_codes p
WHERE c.system_code = 'HS2022' AND length(c.code) = 4 AND c.parent_class_id IS NULL
  AND p.system_code = 'HS2022' AND p.code = left(c.code, 2);

-- 2. One code list for both datasets and both flows: the total, every chapter, then what was asked before
--    and the import headings.
UPDATE catalog.connector_configs c
SET config = c.config || jsonb_build_object(
      'flowCode', CASE d.dataset_code WHEN 'UNCOMTRADE_VN_REPORTED' THEN '["X", "M"]'::jsonb ELSE '["M", "X"]'::jsonb END,
      'cmdCode', (SELECT jsonb_agg(code ORDER BY code <> 'TOTAL', length(code), code)
                  FROM (SELECT jsonb_array_elements_text(x.config->'cmdCode') AS code
                        FROM catalog.connector_configs x JOIN catalog.source_datasets xd USING (dataset_id)
                        WHERE xd.dataset_code IN ('UNCOMTRADE_VN_REPORTED', 'UNCOMTRADE_PARTNER_MIRROR')
                        UNION
                        SELECT code FROM ref.classification_codes WHERE system_code = 'HS2022' AND length(code) = 2
                        UNION
                        SELECT unnest(ARRAY['1001','1005','1201','2304','2601','2701','2709','2710','2711','3004','3901','3902','5201','7204','7403','8473','8524','8529','8534','8541','8703','8704','8708'])) a))
FROM catalog.source_datasets d
WHERE d.dataset_id = c.dataset_id AND d.dataset_code IN ('UNCOMTRADE_VN_REPORTED', 'UNCOMTRADE_PARTNER_MIRROR');

-- 0 World; 490 is Taiwan; 699 India. New: Indonesia, Malaysia, Singapore, Kuwait, Brazil, Argentina.
UPDATE catalog.connector_configs c
SET config = c.config || '{"partnerCode": "0,842,156,392,410,528,276,380,724,56,826,36,124,12,344,699,608,643,764,490,360,458,702,414,76,32"}'
FROM catalog.source_datasets d
WHERE d.dataset_id = c.dataset_id AND d.dataset_code = 'UNCOMTRADE_VN_REPORTED';

-- New: Taiwan, Thailand, Indonesia, Malaysia, Singapore, Australia, India.
UPDATE catalog.connector_configs c
SET config = c.config || '{"reporters": ["842","156","392","410","528","276","380","724","56","826","490","764","360","458","702","36","699"]}'
FROM catalog.source_datasets d
WHERE d.dataset_id = c.dataset_id AND d.dataset_code = 'UNCOMTRADE_PARTNER_MIRROR';

UPDATE catalog.source_datasets SET
  description = 'Viet Nam as reporter, annual, exports (FOB) and imports (CIF): total, every HS chapter and selected codes. '
             || 'Comtrade had Viet Nam data only to 2023 in 10/2026, so this set is used for 2022-2023 history and '
             || 'cross-checks; 2024 onward comes from the partner mirror.'
WHERE dataset_code = 'UNCOMTRADE_VN_REPORTED';

UPDATE catalog.source_datasets SET
  name = 'UN Comtrade: partners'' trade with Viet Nam (mirror)',
  description = 'Partner countries as reporter, Viet Nam as partner, annual, on partner timing. Flow M (usually CIF) is what '
             || 'the partner bought from Viet Nam, flow X (FOB) what it sold to Viet Nam. 17 partners: USA, China, Japan, '
             || 'Korea, Netherlands, Germany, Italy, Spain, Belgium, UK, Taiwan, Thailand, Indonesia, Malaysia, Singapore, '
             || 'Australia, India.'
WHERE dataset_code = 'UNCOMTRADE_PARTNER_MIRROR';

-- 3. Half-month tables of both sides
UPDATE catalog.connector_configs c
SET config = jsonb_set(c.config, '{forms}', '["013.K", "014.K"]')
FROM catalog.source_datasets d
WHERE d.dataset_id = c.dataset_id AND d.dataset_code = 'VN_CUSTOMS_TRADE_HALFMONTH';

-- 4. Comparability
INSERT INTO catalog.dataset_indicator_map
  (dataset_id, indicator_id, source_series_code, definition_note, basis, comparability_group, expected_gap_note)
SELECT d.dataset_id, i.indicator_id, v.series, v.definition, v.basis, v.grp, v.gap
FROM (VALUES
 ('VN_CUSTOMS_TRADE_HALFMONTH', NULL, 'Preliminary imports for a half month', 'CIF, USD, preliminary', 'VN_CUSTOMS_BASIS_M',
  'Preliminary; sum of halves can differ from the official month'),
 ('UNCOMTRADE_VN_REPORTED', 'M', 'Viet Nam-reported imports by HS code (stored in obs.trade_flows)', 'CIF, USD, HS detail',
  'VN_CUSTOMS_BASIS_M', 'Annual, by HS code; Customs commodity groups are built differently'),
 ('UNCOMTRADE_PARTNER_MIRROR', 'X (partner)', 'Partners'' exports to Viet Nam (stored in obs.trade_flows)',
  'FOB, USD, partner timing', 'PARTNER_MIRROR_FOB',
  'Mirror data differs by freight and insurance, timing, goods shipped through a third country and partner attribution; a gap is expected, not a contradiction')
) AS v(dataset_code, series, definition, basis, grp, gap)
JOIN catalog.source_datasets d ON d.dataset_code = v.dataset_code
JOIN ref.indicators i ON i.indicator_code = 'IMPORT_VALUE'
WHERE NOT EXISTS (SELECT 1 FROM catalog.dataset_indicator_map m
                  WHERE m.dataset_id = d.dataset_id AND m.indicator_id = i.indicator_id);

COMMIT;

SELECT d.dataset_code, c.config->'flowCode' AS flows, c.config->'forms' AS forms,
       jsonb_array_length(c.config->'cmdCode') AS hs_codes, jsonb_array_length(c.config->'reporters') AS reporters
FROM catalog.connector_configs c JOIN catalog.source_datasets d USING (dataset_id)
WHERE d.dataset_code LIKE 'UNCOMTRADE%' OR d.dataset_code = 'VN_CUSTOMS_TRADE_HALFMONTH' ORDER BY 1;
