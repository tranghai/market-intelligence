-- Seed cho pilot đa ngành. Đề xuất của Claude; mã cảng, chỉ tiêu cần xác minh ở tuần 0.
INSERT INTO ref.classification_systems (system_code, name, legal_basis) VALUES
 ('MI_SECTOR','Ngành pilot của Market Intelligence', NULL),
 ('VN_CUSTOMS_GOODS','Nhóm hàng chủ yếu trong báo cáo thống kê của Hải quan', 'Biểu 014.K, 020.T của Cục Hải quan'),
 ('MI_ECOM_CATEGORY','Ngành hàng trên sàn TMĐT (theo nguồn báo cáo)', NULL);

INSERT INTO ref.classification_codes (system_code, code, name_vi, name_en, level) VALUES
 ('MI_SECTOR','EXPORT','Xuất khẩu','Exports',1),
 ('MI_SECTOR','MARITIME','Hàng hải, cảng biển','Maritime and ports',1),
 ('MI_SECTOR','ECOMMERCE','Thương mại điện tử','E-commerce',1),
 ('MI_SECTOR','FNB','Dịch vụ ăn uống','Food and beverage service',1),
 ('VN_CUSTOMS_GOODS','SEAFOOD','Hàng thủy sản',NULL,1),
 ('VN_CUSTOMS_GOODS','COFFEE','Cà phê',NULL,1),
 ('VN_CUSTOMS_GOODS','PHONES','Điện thoại các loại và linh kiện',NULL,1),
 ('VN_CUSTOMS_GOODS','ELECTRONICS','Máy vi tính, sản phẩm điện tử và linh kiện',NULL,1),
 ('VN_CUSTOMS_GOODS','TEXTILES','Hàng dệt, may',NULL,1);

-- Ngành pilot -> mã HS (crosswalk n:m, dùng để lọc khi hỏi "xuất khẩu cà phê")
INSERT INTO ref.classification_crosswalk (from_class_id, to_class_id, relation)
SELECT a.class_id, b.class_id, 'n:m'
FROM ref.classification_codes a, ref.classification_codes b
WHERE a.system_code='VN_CUSTOMS_GOODS' AND a.code='COFFEE'
  AND b.system_code='HS2022' AND b.code IN ('0901','2101');

INSERT INTO ref.units (unit_code, name_vi, quantity_kind) VALUES
 ('TEU','TEU (container 20 feet quy đổi)','count'),
 ('VESSEL_CALL','Lượt tàu','count'),
 ('ORDER','Đơn hàng','count'),
 ('STORE','Cửa hàng','count')
ON CONFLICT DO NOTHING;

INSERT INTO ref.indicators (indicator_code, name_vi, default_unit_code, is_additive, topic, sector_codes, external_codes) VALUES
 ('EXPORT_VALUE','Kim ngạch xuất khẩu','USD',true,'trade','{EXPORT}','{}'),
 ('IMPORT_VALUE','Kim ngạch nhập khẩu','USD',true,'trade','{EXPORT}','{}'),
 ('PORT_CARGO_TONNES','Khối lượng hàng hóa thông qua cảng biển','TONNE',true,'maritime','{MARITIME}','{}'),
 ('PORT_CONTAINER_TEU','Sản lượng container thông qua cảng','TEU',true,'maritime','{MARITIME}','{"WB":"IS.SHP.GOOD.TU"}'),
 ('LINER_CONNECTIVITY','Chỉ số kết nối vận tải biển định tuyến (LSCI)','INDEX_PREV_YEAR_100',false,'maritime','{MARITIME}','{"WB":"IS.SHP.GCNW.XQ"}'),
 ('VESSEL_CALLS','Lượt tàu biển ra vào cảng','VESSEL_CALL',true,'maritime','{MARITIME}','{}'),
 ('ECOM_GMV','Giá trị giao dịch TMĐT (GMV)','USD',true,'ecommerce','{ECOMMERCE}','{}'),
 ('ECOM_PLATFORM_SALES','Doanh số trên sàn TMĐT','VND_BN',true,'ecommerce','{ECOMMERCE}','{}'),
 ('ECOM_UNITS_SOLD','Sản lượng sản phẩm bán trên sàn','COUNT',true,'ecommerce','{ECOMMERCE}','{}'),
 ('ECOM_ACTIVE_SHOPS','Số shop có đơn hàng','COUNT',true,'ecommerce','{ECOMMERCE}','{}'),
 ('FNB_REVENUE','Doanh thu dịch vụ ăn uống','VND_BN',true,'fnb','{FNB}','{}'),
 ('FNB_STORE_COUNT','Số cửa hàng ăn uống','STORE',true,'fnb','{FNB}','{}');
-- Ghi chú: LSCI không có đơn vị chỉ số "năm trước = 100"; tuần 0 thêm đơn vị INDEX_BASE riêng theo metadata của UNCTAD.
