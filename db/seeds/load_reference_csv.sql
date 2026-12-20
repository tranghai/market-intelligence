-- =====================================================================
-- Load reference data from the CSV files in db/reference/.
-- Draft by Claude, 2026-12-17. Run from the db/ folder (build_db.sh and
-- build_db.ps1 do), because \copy paths are relative to psql's folder.
-- Safe to run again: every insert is an upsert.
--
--   vn_provinces_2025.csv          34 provinces from 1 Jul 2025 (QĐ 19/2025/QĐ-TTg, Phụ lục I)
--   vn_provinces_2008.csv          63 provinces, 1 Aug 2008 to 30 Jun 2025
--   vn_province_crosswalk_2025.csv old code -> new code (NQ 202/2025/QH15).
--                                  Provinces merged whole, so each weight is 1.
--   hs_codes.csv                   HS2022 chapters and headings for the pilot sectors (not the full list)
--   vsic_2025.csv                  VSIC 2025 codes (header only until filled from QĐ 36/2025/QĐ-TTg)
-- =====================================================================
\set ON_ERROR_STOP 1

CREATE TEMP TABLE _prov_new (code text, name_vi text, name_en text, unit_type text);
CREATE TEMP TABLE _prov_old (code text, name_vi text, name_en text, unit_type text);
CREATE TEMP TABLE _prov_xw  (old_code text, new_code text);
CREATE TEMP TABLE _hs   (system_code text, code text, name_en text, name_vi text, level smallint, parent_code text);
CREATE TEMP TABLE _vsic (code text, name_vi text, name_en text, level smallint, parent_code text);

\copy _prov_new FROM 'reference/vn_provinces_2025.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8')
\copy _prov_old FROM 'reference/vn_provinces_2008.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8')
\copy _prov_xw  FROM 'reference/vn_province_crosswalk_2025.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8')
\copy _hs   FROM 'reference/hs_codes.csv'  WITH (FORMAT csv, HEADER true, ENCODING 'UTF8')
\copy _vsic FROM 'reference/vsic_2025.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8')

-- Sanity checks before anything is written
DO $$
BEGIN
  IF (SELECT count(DISTINCT code) FROM _prov_new) <> 34 THEN RAISE EXCEPTION 'expected 34 current provinces'; END IF;
  IF (SELECT count(DISTINCT code) FROM _prov_old) <> 63 THEN RAISE EXCEPTION 'expected 63 old provinces'; END IF;
  IF EXISTS (SELECT 1 FROM _prov_xw x LEFT JOIN _prov_old o ON o.code = x.old_code WHERE o.code IS NULL)
  OR EXISTS (SELECT 1 FROM _prov_xw x LEFT JOIN _prov_new n ON n.code = x.new_code WHERE n.code IS NULL)
  OR (SELECT count(DISTINCT old_code) FROM _prov_xw) <> 63 THEN
    RAISE EXCEPTION 'crosswalk must map each of the 63 old codes to one of the 34 new codes';
  END IF;
  IF (SELECT count(*) FROM ref.geographies WHERE code_system = 'ISO3166' AND code = 'VNM') <> 1 THEN
    RAISE EXCEPTION 'country VNM missing: run seed_reference.sql first';
  END IF;
END $$;

-- Current provinces (two-level structure from 1 Jul 2025)
INSERT INTO ref.geographies (code_system, code, name_vi, name_en, admin_level, parent_geo_id, valid_from, legal_basis)
SELECT 'VN_ADMIN_2025', p.code, p.name_vi, p.name_en, 1, c.geo_id, '2025-07-01',
       'QĐ 19/2025/QĐ-TTg; NQ 202/2025/QH15'
FROM _prov_new p
CROSS JOIN (SELECT geo_id FROM ref.geographies WHERE code_system = 'ISO3166' AND code = 'VNM') c
ON CONFLICT (code_system, code, valid_from)
DO UPDATE SET name_vi = EXCLUDED.name_vi, name_en = EXCLUDED.name_en, legal_basis = EXCLUDED.legal_basis;

-- Old provinces, closed on 30 Jun 2025
INSERT INTO ref.geographies (code_system, code, name_vi, name_en, admin_level, parent_geo_id, valid_from, valid_to, legal_basis)
SELECT 'VN_ADMIN_2004', p.code, p.name_vi, p.name_en, 1, c.geo_id, '2008-08-01', '2025-06-30',
       'QĐ 124/2004/QĐ-TTg; 63 provinces from 1 Aug 2008'
FROM _prov_old p
CROSS JOIN (SELECT geo_id FROM ref.geographies WHERE code_system = 'ISO3166' AND code = 'VNM') c
ON CONFLICT (code_system, code, valid_from)
DO UPDATE SET name_vi = EXCLUDED.name_vi, name_en = EXCLUDED.name_en, valid_to = EXCLUDED.valid_to;

-- Old -> new
INSERT INTO ref.geography_crosswalk (from_geo_id, to_geo_id, weight, method, legal_basis)
SELECT o.geo_id, n.geo_id, 1, 'full_merge', 'NQ 202/2025/QH15'
FROM _prov_xw x
JOIN ref.geographies o ON o.code_system = 'VN_ADMIN_2004' AND o.code = x.old_code AND o.valid_from = '2008-08-01'
JOIN ref.geographies n ON n.code_system = 'VN_ADMIN_2025' AND n.code = x.new_code AND n.valid_from = '2025-07-01'
ON CONFLICT (from_geo_id, to_geo_id) DO NOTHING;

-- HS codes: parents first, then link children to parents
INSERT INTO ref.classification_codes (system_code, code, name_en, name_vi, level)
SELECT system_code, code, name_en, name_vi, level FROM _hs
ON CONFLICT (system_code, code) DO UPDATE
  SET name_en = COALESCE(EXCLUDED.name_en, ref.classification_codes.name_en),
      name_vi = COALESCE(EXCLUDED.name_vi, ref.classification_codes.name_vi),
      level   = COALESCE(EXCLUDED.level,   ref.classification_codes.level);
UPDATE ref.classification_codes c SET parent_class_id = p.class_id
FROM _hs h JOIN ref.classification_codes p ON p.system_code = h.system_code AND p.code = h.parent_code
WHERE c.system_code = h.system_code AND c.code = h.code AND h.parent_code IS NOT NULL;

-- VSIC 2025
INSERT INTO ref.classification_codes (system_code, code, name_vi, name_en, level)
SELECT 'VSIC2025', code, name_vi, name_en, level FROM _vsic
ON CONFLICT (system_code, code) DO UPDATE
  SET name_vi = EXCLUDED.name_vi, name_en = COALESCE(EXCLUDED.name_en, ref.classification_codes.name_en),
      level = EXCLUDED.level;
UPDATE ref.classification_codes c SET parent_class_id = p.class_id
FROM _vsic v JOIN ref.classification_codes p ON p.system_code = 'VSIC2025' AND p.code = v.parent_code
WHERE c.system_code = 'VSIC2025' AND c.code = v.code AND v.parent_code IS NOT NULL;

SELECT 'provinces 2025' AS loaded, count(*) FROM ref.geographies WHERE code_system = 'VN_ADMIN_2025'
UNION ALL SELECT 'provinces 2008-2025', count(*) FROM ref.geographies WHERE code_system = 'VN_ADMIN_2004'
UNION ALL SELECT 'province crosswalk rows', count(*) FROM ref.geography_crosswalk
UNION ALL SELECT 'HS codes', count(*) FROM ref.classification_codes WHERE system_code LIKE 'HS%'
UNION ALL SELECT 'VSIC 2025 codes', count(*) FROM ref.classification_codes WHERE system_code = 'VSIC2025';
