-- =====================================================================
-- Migration 0002: pilot đa ngành (xuất khẩu, hàng hải, thương mại điện tử, F&B)
-- Đề xuất của Claude ngày 2026-12-17 sau khi chủ dự án đổi pilot sang đa ngành.
-- Chạy sau schema.sql (0001) và seed_reference.sql.
--
-- Thay đổi:
--  1. Sửa lỗi của 0001: hai nguồn cùng báo một chỉ tiêu (World Bank và Cục Thống kê
--     cùng báo dân số) bị khóa duy nhất chặn. Thêm dataset_id vào grain để các nguồn
--     cùng tồn tại; đây cũng là điều kiện để chấm cross-validation.
--  2. Taxonomy ngành pilot (MI_SECTOR) ánh xạ sang VSIC/HS qua crosswalk sẵn có.
--  3. ref.facilities cho cảng biển, bến container (mã UN/LOCODE).
--  4. Quan sát gắn được với cảng (sản lượng TEU theo cảng) và công ty/sàn
--     (GMV theo sàn, số cửa hàng theo chuỗi).
--  5. trade_flows nhận cả số Hải quan (nhóm hàng chủ yếu, có tách FDI) bên cạnh Comtrade (HS).
-- =====================================================================

-- 1. Nguồn là một phần của grain -----------------------------------------
ALTER TABLE obs.indicator_observations ADD COLUMN dataset_id uuid REFERENCES catalog.source_datasets;
UPDATE obs.indicator_observations o SET dataset_id = r.dataset_id
  FROM obs.dataset_releases r WHERE r.release_id = o.release_id;
ALTER TABLE obs.indicator_observations ALTER COLUMN dataset_id SET NOT NULL;

-- 3. Cảng, bến ------------------------------------------------------------
CREATE TABLE ref.facilities (
  facility_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  facility_type  text NOT NULL CHECK (facility_type IN ('seaport','port_area','terminal','inland_port','airport','industrial_park','warehouse')),
  code_system    text NOT NULL DEFAULT 'UNLOCODE',   -- UNLOCODE, VN_PORT_REGISTRY, internal
  code           text NOT NULL,                      -- vd. VNHPH, VNCMT (xác minh ở tuần 0)
  name_vi        text NOT NULL,
  name_en        text,
  geo_id         uuid REFERENCES ref.geographies,
  parent_facility_id uuid REFERENCES ref.facilities,  -- bến thuộc khu cảng
  operator_company_id uuid REFERENCES entity.companies,
  valid_from     date,
  valid_to       date,
  attributes     jsonb NOT NULL DEFAULT '{}',        -- {"max_dwt":214000,"berths":..}
  UNIQUE (code_system, code)
);
CREATE INDEX ON ref.facilities USING gin (name_vi gin_trgm_ops);

-- 4. Quan sát gắn cảng hoặc công ty ---------------------------------------
ALTER TABLE obs.indicator_observations
  ADD COLUMN facility_id uuid REFERENCES ref.facilities,
  ADD COLUMN company_id  uuid REFERENCES entity.companies;

DROP INDEX obs.indicator_obs_grain_uq;
CREATE UNIQUE INDEX indicator_obs_grain_uq ON obs.indicator_observations
  (dataset_id, indicator_id, geo_id,
   COALESCE(class_id,   '00000000-0000-0000-0000-000000000000'::uuid),
   COALESCE(facility_id,'00000000-0000-0000-0000-000000000000'::uuid),
   COALESCE(company_id, '00000000-0000-0000-0000-000000000000'::uuid),
   dimensions_hash, period_start, period_end, revision_no);
CREATE INDEX indicator_obs_facility_ix ON obs.indicator_observations (facility_id, indicator_id, period_start) WHERE facility_id IS NOT NULL;
CREATE INDEX indicator_obs_company_ix  ON obs.indicator_observations (company_id, indicator_id, period_start) WHERE company_id IS NOT NULL;

-- 2. Taxonomy ngành pilot -------------------------------------------------
ALTER TABLE ref.indicators ADD COLUMN sector_codes text[] NOT NULL DEFAULT '{}';
ALTER TABLE doc.documents  ADD COLUMN sector_codes text[] NOT NULL DEFAULT '{}';
ALTER TABLE entity.companies ADD COLUMN sector_codes text[] NOT NULL DEFAULT '{}';
CREATE INDEX ON ref.indicators USING gin (sector_codes);
CREATE INDEX ON doc.documents  USING gin (sector_codes);
CREATE INDEX ON entity.companies USING gin (sector_codes);

ALTER TABLE entity.companies DROP CONSTRAINT companies_company_type_check;
ALTER TABLE entity.companies ADD CONSTRAINT companies_company_type_check
  CHECK (company_type IN ('listed','private','foreign','household_business','group','brand',
                          'platform','port_operator','shipping_line','logistics','exporter'));

-- 5. trade_flows: số Hải quan và Comtrade cùng tồn tại ---------------------
ALTER TABLE obs.trade_flows
  ADD COLUMN dataset_id uuid REFERENCES catalog.source_datasets,
  ADD COLUMN dimensions jsonb NOT NULL DEFAULT '{}',   -- {"enterprise":"FDI"}
  ADD COLUMN dimensions_hash text GENERATED ALWAYS AS (md5(dimensions::text)) STORED,
  ADD COLUMN period_end date,
  ADD COLUMN is_preliminary boolean NOT NULL DEFAULT false;
UPDATE obs.trade_flows t SET dataset_id = r.dataset_id FROM obs.dataset_releases r WHERE r.release_id = t.release_id;
ALTER TABLE obs.trade_flows ALTER COLUMN dataset_id SET NOT NULL;
ALTER TABLE obs.trade_flows DROP CONSTRAINT trade_flows_frequency_check;
ALTER TABLE obs.trade_flows ADD CONSTRAINT trade_flows_frequency_check CHECK (frequency IN ('M','Y','H'));  -- H = kỳ nửa tháng của Hải quan
ALTER TABLE obs.trade_flows DROP CONSTRAINT trade_flows_reporter_geo_id_partner_geo_id_flow_code_class__key;
CREATE UNIQUE INDEX trade_flows_grain_uq ON obs.trade_flows
  (dataset_id, reporter_geo_id, partner_geo_id, flow_code, class_id, dimensions_hash,
   period_start, frequency, revision_no);

-- View: so sánh nhiều nguồn cho cùng một chỉ tiêu (đầu vào cho cross-validation)
CREATE VIEW obs.v_multi_source_observations AS
SELECT i.indicator_code, g.code AS geo_code, o.period_start, o.period_end,
       o.facility_id, o.company_id, o.dimensions,
       count(DISTINCT o.dataset_id) AS n_sources,
       min(o.value) AS min_value, max(o.value) AS max_value,
       CASE WHEN min(o.value) > 0 THEN max(o.value)/min(o.value) - 1 END AS rel_spread,
       array_agg(DISTINCT d.dataset_code) AS datasets
FROM obs.indicator_observations o
JOIN ref.indicators i ON i.indicator_id = o.indicator_id
JOIN ref.geographies g ON g.geo_id = o.geo_id
JOIN catalog.source_datasets d ON d.dataset_id = o.dataset_id
WHERE o.is_latest AND d.license_status = 'APPROVED'
GROUP BY 1,2,3,4,5,6,7
HAVING count(DISTINCT o.dataset_id) > 1;
