-- =====================================================================
-- 0012: which legal texts are in force on a given day.
-- Draft by Claude, 2026-12-22. Runs after 0011. Safe to run more than once
-- and on a database with data: it adds two tables, a column, a view and a
-- function, and changes no row.
--
-- doc.legal_register holds one row per legal text by its number (e.g.
-- 14/2026/TT-BCT), filled from registry/legal_register.yaml by
-- `python -m mi.docs.legal_register`. doc.legal_relations says which text
-- amends, repeals or corrects which, also by number, so a relation can name a
-- text that is not loaded. doc.documents.doc_number ties a loaded document to
-- its register row; the document loader reads the number from the text
-- ("Số: 14/2026/TT-BCT") or the file name.
--
-- A text is in force on day D when effective_from <= D (or unknown) and no
-- repeal has taken effect by D. effective_to, when given, overrides.
-- =====================================================================
CREATE TABLE IF NOT EXISTS doc.legal_register (
  doc_number     text PRIMARY KEY,                 -- 14/2026/TT-BCT
  title          text NOT NULL,
  agreement      text,                             -- EVFTA, CPTPP, RCEP, UKVFTA ...
  issuer         text,
  issued_on      date,
  effective_from date,
  effective_to   date,                             -- only when known apart from a repeal
  source_url     text,                             -- page that states the dates
  note           text,
  updated_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS doc.legal_relations (
  from_doc       text NOT NULL REFERENCES doc.legal_register (doc_number) ON DELETE CASCADE,
  relation       text NOT NULL CHECK (relation IN ('amends', 'repeals', 'corrects', 'consolidates')),
  to_doc         text NOT NULL,                    -- may be a text not in the register
  effective_on   date,                             -- NULL: from_doc's own effective_from
  note           text,
  PRIMARY KEY (from_doc, relation, to_doc)
);
CREATE INDEX IF NOT EXISTS legal_relations_to_idx ON doc.legal_relations (to_doc);

ALTER TABLE doc.documents ADD COLUMN IF NOT EXISTS doc_number text;
CREATE INDEX IF NOT EXISTS documents_doc_number_idx ON doc.documents (doc_number);

-- One row per register entry: when it stops being in force, and what changed it.
CREATE OR REPLACE VIEW doc.v_legal_status AS
SELECT r.doc_number, r.title, r.agreement, r.issuer, r.issued_on, r.effective_from,
       COALESCE(r.effective_to, rep.repealed_on) AS in_force_until,
       rep.repealed_by, am.amended_by, r.source_url, r.note
FROM doc.legal_register r
LEFT JOIN LATERAL (
  SELECT min(COALESCE(x.effective_on, f.effective_from)) AS repealed_on,
         array_agg(x.from_doc ORDER BY COALESCE(x.effective_on, f.effective_from)) AS repealed_by
  FROM doc.legal_relations x JOIN doc.legal_register f ON f.doc_number = x.from_doc
  WHERE x.to_doc = r.doc_number AND x.relation = 'repeals') rep ON true
LEFT JOIN LATERAL (
  SELECT array_agg(x.from_doc || COALESCE(' (' || COALESCE(x.effective_on, f.effective_from)::text || ')', '')
                   ORDER BY COALESCE(x.effective_on, f.effective_from)) AS amended_by
  FROM doc.legal_relations x JOIN doc.legal_register f ON f.doc_number = x.from_doc
  WHERE x.to_doc = r.doc_number AND x.relation = 'amends') am ON true;

-- in_force, not_yet, expired, or unknown (no register row).
CREATE OR REPLACE FUNCTION doc.legal_status(p_doc_number text, p_on date)
RETURNS text LANGUAGE sql STABLE AS $$
  SELECT CASE
    WHEN s.doc_number IS NULL THEN 'unknown'
    WHEN s.effective_from IS NOT NULL AND s.effective_from > p_on THEN 'not_yet'
    WHEN s.in_force_until IS NOT NULL AND s.in_force_until <= p_on THEN 'expired'
    ELSE 'in_force' END
  FROM (SELECT 1) one LEFT JOIN doc.v_legal_status s ON s.doc_number = p_doc_number
$$;

-- Read for every role, write for ingestion (the register loader runs as mi_ingest).
DO $$
DECLARE r text;
BEGIN
  FOREACH r IN ARRAY ARRAY['mi_app', 'mi_ingest', 'mi_reviewer', 'mi_readonly'] LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('GRANT SELECT ON doc.legal_register, doc.legal_relations, doc.v_legal_status TO %I', r);
      EXECUTE format('GRANT EXECUTE ON FUNCTION doc.legal_status(text, date) TO %I', r);
    END IF;
  END LOOP;
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mi_ingest') THEN
    GRANT INSERT, UPDATE, DELETE ON doc.legal_register, doc.legal_relations TO mi_ingest;
  END IF;
END $$;
