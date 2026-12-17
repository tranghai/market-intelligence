-- Dữ liệu tham chiếu tối thiểu cho pilot. Đề xuất của Claude, cần xác minh ở tuần 0.
INSERT INTO ref.units (unit_code, name_vi, quantity_kind, base_unit_code, factor_to_base) VALUES
 ('VND','Đồng','currency',NULL,NULL),
 ('VND_BN','Tỷ đồng','currency','VND',1000000000),
 ('USD','Đô la Mỹ','currency',NULL,NULL),
 ('PERSON','Người','count',NULL,NULL),
 ('THOUSAND_PERSON','Nghìn người','count','PERSON',1000),
 ('PCT','Phần trăm','ratio',NULL,NULL),
 ('KG','Kilogam','mass',NULL,NULL),
 ('TONNE','Tấn','mass','KG',1000),
 ('INDEX_PREV_YEAR_100','Chỉ số, cùng kỳ năm trước = 100','index',NULL,NULL),
 ('COUNT','Đơn vị','count',NULL,NULL);

INSERT INTO ref.classification_systems (system_code, name, valid_from, valid_to, legal_basis) VALUES
 ('VSIC2018','Hệ thống ngành kinh tế Việt Nam 2018','2018-08-20','2025-11-14','QĐ 27/2018/QĐ-TTg'),
 ('VSIC2025','Hệ thống ngành kinh tế Việt Nam 2025','2025-11-15',NULL,'QĐ 36/2025/QĐ-TTg'),
 ('HS2022','Harmonized System 2022','2022-01-01',NULL,'WCO');

INSERT INTO ref.classification_codes (system_code, code, name_vi, level) VALUES
 ('HS2022','0901','Cà phê, rang hoặc chưa rang',2),
 ('HS2022','2101','Chất chiết xuất, tinh chất cà phê, chè',2);
-- Mã VSIC cho dịch vụ đồ uống: nạp từ bảng chính thức, không gõ tay.

INSERT INTO ref.geographies (code_system, code, name_vi, name_en, admin_level, valid_from, legal_basis) VALUES
 ('ISO3166','VNM','Việt Nam','Viet Nam',0,'1976-07-02',NULL);
INSERT INTO ref.geographies (code_system, code, name_vi, admin_level, parent_geo_id, valid_from, legal_basis)
SELECT 'VN_ADMIN_2025', v.code, v.name, 1, g.geo_id, '2025-07-01', 'QĐ 19/2025/QĐ-TTg; NQ 202/2025/QH15'
FROM (VALUES ('01','Thành phố Hà Nội'), ('79','Thành phố Hồ Chí Minh')) AS v(code,name)
CROSS JOIN ref.geographies g WHERE g.code_system='ISO3166' AND g.code='VNM';
-- 32 tỉnh còn lại, mã Đồng Nai và Tây Ninh mới, 63 tỉnh cũ (VN_ADMIN_2004, valid_to 2025-06-30)
-- và crosswalk nạp từ QĐ 19/2025 bằng script, không gõ tay.

INSERT INTO catalog.licenses (code, name, url, commercial_use, redistribution, attribution_text) VALUES
 ('CC-BY-4.0','Creative Commons Attribution 4.0','https://creativecommons.org/licenses/by/4.0/',true,true,'Nguồn: World Bank, CC BY 4.0'),
 ('NSO-cite-source','Cục Thống kê: trích dẫn phải ghi nguồn',NULL,NULL,NULL,'Nguồn: Cục Thống kê'),
 ('ToS-restricted','Điều khoản website hạn chế tái sử dụng',NULL,false,false,NULL),
 ('TENANT-PRIVATE','Dữ liệu riêng của tenant',NULL,NULL,false,NULL);
