-- =====================================================================
-- 0013: Which HS codes each Customs main commodity group covers. Draft by Claude, 2026-12-22.
-- Runs after 0012. Safe to run more than once, and safe on a database that already has data.
--
-- Source: Quyết định 382/QĐ-CHQ, 13/3/2026, Cục Hải quan, "Bảng tương quan mã số thống kê và
-- mã số hàng hóa" (replaces 3014/QĐ-TCHQ of 6/12/2023; HS codes as in Thông tư 31/2022/TT-BTC).
-- Rows below are the export groups of the week 1 brief (coffee, seafood, textiles) and the textile
-- groups next to them, so that no HS code is counted in two export groups. Read from the decision's
-- table on 2026-12-22; check the 58xx subheadings against the decision before approving.
--
-- 1. ref.customs_group_hs: one row per HS prefix (chapter where the decision lists all its headings,
--    heading, subheading or 8-digit national line) that
--    a group covers, with the decision it comes from and the day it starts. A trailing "*" in the
--    decision is dropped: 58061* means every code under 58061.
-- 2. ref.customs_groups_for_hs(hs, day): the groups an HS code belongs to. match = 'full' when the
--    code sits under a listed prefix, 'partial' when the code is broader than a listed prefix (HS6
--    210390 holds the seafood line 21039012 and other sauces), so mirror data at that code only
--    approximates the group.
-- 3. The coffee crosswalk row to HS 2101 (which also holds tea and maté extracts) becomes 210111 and
--    210112, as in the decision.
-- 4. ref.v_customs_group_comtrade_codes: the HS codes to ask UN Comtrade for, per group. Comtrade
--    takes 2, 4 or 6 digits: a 5-digit prefix such as 58061 is asked for as 580610 (its only HS6
--    line), and an 8-digit national line (21039012, 58063190, 43040010...) cannot be asked for, so
--    it is listed with cmd_code NULL and the group's Comtrade figure leaves it out.
-- 5. Both Comtrade datasets also ask for the codes of COFFEE, SEAFOOD and TEXTILES (earlier codes stay,
--    so nothing loaded before changes meaning), and the HS codes they need are added to HS2022.
--    About 85 codes a year: more than the public preview's 500 rows, so COMTRADE_API_KEY is needed.
-- 6. obs.v_comtrade_by_customs_group: Comtrade rows summed per Customs group, with how many of the
--    group's codes were found, so a partial sum is visible.
-- =====================================================================
\set ON_ERROR_STOP 1
BEGIN;

CREATE TABLE IF NOT EXISTS ref.customs_group_hs (
  group_class_id uuid NOT NULL REFERENCES ref.classification_codes,
  hs_prefix      text NOT NULL CHECK (hs_prefix ~ '^[0-9]{2,8}$'),
  valid_from     date NOT NULL,
  valid_to       date,
  legal_basis    text NOT NULL,
  note           text,
  PRIMARY KEY (group_class_id, hs_prefix, valid_from),
  CHECK (valid_to IS NULL OR valid_to > valid_from)
);
COMMENT ON TABLE ref.customs_group_hs IS
  'HS prefixes in each Customs main commodity group (VN_CUSTOMS_GOODS), from the Customs correlation table.';

-- Prefix lists: a range a-b is written out heading by heading.
WITH src(group_code, prefixes, note) AS (VALUES
 ('SEAFOOD', '03,1604,1605,21039012', 'Statistical code 2101; chapter 03 is headings 0301 to 0309, all in the group'),
 ('COFFEE', '0901,210111,210112', 'Statistical code 1901; quantity in tonnes'),
 ('TEXTILES', '5007,5111-5113,5208-5212,5309-5311,5407,5408,5512-5516,5801-5804,58061,58062,58063190,580639,58064,5809,5901,5903,60,6101-6116,61171,6201-6216,6301-6304',
  'Statistical codes 1801 and 6701; chapter 60 is headings 6001 to 6006; 5902 is in TECHNICAL_FABRICS'),
 ('FABRICS', '5007,5111-5113,5208-5212,5309-5311,5407,5408,5512-5516,5801-5804,58061,58062,58063190,580639,58064,5809,5901,5903,60',
  'Statistical code 6701; printed under Hàng dệt, may'),
 ('TECHNICAL_FABRICS', '5902,5907,5911', 'Statistical code 6702'),
 ('OTHER_MADE_UP_TEXTILES', '6305-6310', 'Statistical code 1804; on the export list from 2026'),
 ('YARN_FIBRES', '5004-5006,5106-5110,5205-5207,5306-5308,5402-5406,5503,5504,5506,5507,5509,5510,5511', 'Statistical code 4201; quantity in tonnes'),
 ('TEXTILE_LEATHER_INPUTS', '39262,4101-4107,4112-4115,4301,4302,43031,4304001,5001,5002,5101-5105,5204,5401,5501,5502,5508,5601-5607,5807,5808,5810,5811,61178,61179,6217,6406,8308,9606,9607',
  'Statistical code 1803')
),
items AS (
  SELECT s.group_code, s.note, trim(p) AS item FROM src s, unnest(string_to_array(s.prefixes, ',')) AS p
),
expanded AS (
  SELECT group_code, note, lpad(n::text, 4, '0') AS hs_prefix
  FROM items, generate_series(split_part(item, '-', 1)::int, split_part(item, '-', 2)::int) AS n
  WHERE item LIKE '%-%'
  UNION ALL
  SELECT group_code, note, item FROM items WHERE item NOT LIKE '%-%'
)
INSERT INTO ref.customs_group_hs (group_class_id, hs_prefix, valid_from, legal_basis, note)
SELECT c.class_id, e.hs_prefix, DATE '2026-03-13', '382/QĐ-CHQ', e.note
FROM expanded e
JOIN ref.classification_codes c ON c.system_code = 'VN_CUSTOMS_GOODS' AND c.code = e.group_code
ON CONFLICT DO NOTHING;

CREATE OR REPLACE FUNCTION ref.customs_groups_for_hs(p_hs text, p_on date DEFAULT current_date)
RETURNS TABLE (group_code text, group_name text, level smallint, match text, hs_prefix text)
LANGUAGE sql STABLE AS $$
  SELECT c.code, c.name_vi, c.level,
         CASE WHEN p_hs LIKE m.hs_prefix || '%' THEN 'full' ELSE 'partial' END,
         m.hs_prefix
  FROM ref.customs_group_hs m
  JOIN ref.classification_codes c ON c.class_id = m.group_class_id
  WHERE (p_hs LIKE m.hs_prefix || '%' OR m.hs_prefix LIKE p_hs || '%')
    AND m.valid_from <= p_on AND (m.valid_to IS NULL OR m.valid_to > p_on)
  ORDER BY c.level, c.code, m.hs_prefix
$$;

-- Coffee: 2101 also holds tea, maté and chicory extracts; the group takes only 210111 and 210112.
INSERT INTO ref.classification_codes (system_code, code, name_vi, name_en, level) VALUES
 ('HS2022', '210111', 'Chất chiết xuất, tinh chất và chất cô đặc từ cà phê', 'Coffee extracts, essences and concentrates', 3),
 ('HS2022', '210112', 'Chế phẩm có thành phần cơ bản là chiết xuất cà phê hoặc có thành phần cơ bản là cà phê', 'Preparations based on coffee extracts or on coffee', 3)
ON CONFLICT (system_code, code) DO NOTHING;
DELETE FROM ref.classification_crosswalk x
USING ref.classification_codes a, ref.classification_codes b
WHERE x.from_class_id = a.class_id AND x.to_class_id = b.class_id
  AND a.system_code = 'VN_CUSTOMS_GOODS' AND a.code = 'COFFEE' AND b.system_code = 'HS2022' AND b.code = '2101';
INSERT INTO ref.classification_crosswalk (from_class_id, to_class_id, relation)
SELECT a.class_id, b.class_id, 'n:m'
FROM ref.classification_codes a, ref.classification_codes b
WHERE a.system_code = 'VN_CUSTOMS_GOODS' AND a.code = 'COFFEE'
  AND b.system_code = 'HS2022' AND b.code IN ('210111', '210112')
ON CONFLICT DO NOTHING;


-- 4. HS codes per group, as Comtrade takes them
CREATE OR REPLACE VIEW ref.v_customs_group_comtrade_codes AS
SELECT c.code AS group_code, c.level, m.hs_prefix, m.valid_from, m.valid_to,
       CASE WHEN length(m.hs_prefix) IN (2, 4, 6) THEN m.hs_prefix
            WHEN length(m.hs_prefix) = 5 THEN m.hs_prefix || '0' END AS cmd_code
FROM ref.customs_group_hs m
JOIN ref.classification_codes c ON c.class_id = m.group_class_id;

-- 5. HS codes Comtrade will return, and the two configs
INSERT INTO ref.classification_codes (system_code, code, level)
SELECT DISTINCT 'HS2022', v.cmd_code, CASE length(v.cmd_code) WHEN 2 THEN 1 WHEN 4 THEN 2 ELSE 3 END::smallint
FROM ref.v_customs_group_comtrade_codes v
WHERE v.group_code IN ('COFFEE', 'SEAFOOD', 'TEXTILES') AND v.cmd_code IS NOT NULL
ON CONFLICT (system_code, code) DO NOTHING;

UPDATE catalog.connector_configs c
SET config = jsonb_set(c.config, '{cmdCode}', (
      SELECT jsonb_agg(code ORDER BY first_pos, code)
      FROM (SELECT code, min(pos) AS first_pos
            FROM (SELECT e.code, e.pos FROM jsonb_array_elements_text(c.config->'cmdCode') WITH ORDINALITY AS e(code, pos)
                  UNION ALL
                  SELECT v.cmd_code, 1000 FROM ref.v_customs_group_comtrade_codes v
                  WHERE v.group_code IN ('COFFEE', 'SEAFOOD', 'TEXTILES') AND v.cmd_code IS NOT NULL) a
            GROUP BY code) b))
FROM catalog.source_datasets d
WHERE d.dataset_id = c.dataset_id AND d.dataset_code IN ('UNCOMTRADE_VN_REPORTED', 'UNCOMTRADE_PARTNER_MIRROR');

-- 6. Comtrade figures per Customs group
CREATE OR REPLACE VIEW obs.v_comtrade_by_customs_group WITH (security_invoker = true) AS
WITH want AS (
  SELECT group_code, cmd_code, count(cmd_code) OVER (PARTITION BY group_code) AS codes_expected,
         bool_or(cmd_code IS NULL) OVER (PARTITION BY group_code) AS has_national_lines
  FROM ref.v_customs_group_comtrade_codes
  WHERE valid_to IS NULL
)
SELECT d.dataset_code, rg.code AS reporter, pg.code AS partner, t.flow_code, t.frequency,
       t.period_start, t.period_end, w.group_code,
       sum(t.trade_value_usd) AS trade_value_usd,
       count(DISTINCT hs.code) AS codes_found,
       max(w.codes_expected) AS codes_expected,
       bool_or(w.has_national_lines) AS leaves_out_national_lines
FROM obs.trade_flows t
JOIN catalog.source_datasets d ON d.dataset_id = t.dataset_id
JOIN ref.classification_codes hs ON hs.class_id = t.class_id AND hs.system_code = 'HS2022'
JOIN want w ON w.cmd_code = hs.code
JOIN ref.geographies rg ON rg.geo_id = t.reporter_geo_id
JOIN ref.geographies pg ON pg.geo_id = t.partner_geo_id
WHERE t.is_latest AND d.dataset_code LIKE 'UNCOMTRADE_%'
GROUP BY d.dataset_code, rg.code, pg.code, t.flow_code, t.frequency, t.period_start, t.period_end, w.group_code;

DO $$
DECLARE r text;
BEGIN
  FOREACH r IN ARRAY ARRAY['mi_app', 'mi_ingest', 'mi_reviewer', 'mi_readonly'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('GRANT SELECT ON ref.customs_group_hs TO %I', r);
      EXECUTE format('GRANT EXECUTE ON FUNCTION ref.customs_groups_for_hs(text, date) TO %I', r);
      EXECUTE format('GRANT SELECT ON ref.v_customs_group_comtrade_codes, obs.v_comtrade_by_customs_group TO %I', r);
    END IF;
  END LOOP;
END $$;

COMMIT;
