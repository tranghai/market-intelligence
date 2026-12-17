-- =====================================================================
-- Migration 0003: multi-source collection governance
-- Draft by Claude, 2026-12-17, for the project owner to review. Not a decided design.
-- Runs after schema.sql (0001), seed_reference.sql, migration_0002_multi_sector.sql
-- and seed_sectors.sql. Explained in the Claude Doc
-- "Market Intelligence: responsibilities, data architecture review and
--  multi-source collection practices" (section "Data architecture review").
--
-- Changes (risk numbers match the Doc):
--  R1  catalog.dataset_rights: one column per permission (store, transform,
--      embed, quote, commercial use, redistribute), excerpt length, cite_only.
--  R2  Triggers enforce content_retention on chunks and evidence excerpts.
--  R3  catalog.dataset_indicator_map + obs.v_comparable_multi_source: only
--      compare sources whose definitions are comparable.
--  R4  Secondary citation fields on evidence (original publisher vs page read).
--  R5  Views switch to security_invoker; tenant_id + RLS on observations.
--  R6  ops.index_outbox + trigger: license/retention changes reach Qdrant.
--  R7  research.pinned_observations(run_id): as-of reads for reproducible runs.
--  R8  obs.v_latest_conflicts: more than one is_latest row per grain.
--  R9  obs.derivation_inputs: lineage for crosswalked and calculated values.
--  R10 evidence.v_dangling_evidence: evidence whose target row is gone.
--  R11 Evidence redaction path (PDP erasure, licence withdrawal).
--  R12 research.claim_checks: per-claim, per-round verification history.
--  R13 entity.company_merges + richer resolution candidates.
--  R14 Freshness SLA columns + ops.v_dataset_freshness.
--  R15 catalog.dq_rules (declared, versioned checks) linked from dq_results.
--  R16 ops.llm_usage attributes cost to ingestion runs and traces.
--  R17 ingest.parsed_artifacts: parsed zone between raw bytes and tables.
-- =====================================================================

-- R1. Rights per dataset ------------------------------------------------
CREATE TABLE catalog.dataset_rights (
  dataset_id          uuid PRIMARY KEY REFERENCES catalog.source_datasets ON DELETE CASCADE,
  may_access          boolean NOT NULL DEFAULT false,
  may_store_raw       boolean NOT NULL DEFAULT false,   -- keep original bytes in raw/
  may_transform       boolean NOT NULL DEFAULT false,   -- parse, normalize, derive
  may_embed           boolean NOT NULL DEFAULT false,   -- vectors / text and data mining
  may_quote           boolean NOT NULL DEFAULT true,    -- short excerpt in evidence and reports
  excerpt_max_chars   int NOT NULL DEFAULT 300 CHECK (excerpt_max_chars BETWEEN 0 AND 2000),
  may_commercial_use  boolean,                          -- NULL = unknown, treated as no
  may_redistribute    boolean,                          -- NULL = unknown, treated as no
  attribution_required boolean NOT NULL DEFAULT true,
  cite_only           boolean NOT NULL DEFAULT false,   -- third-party published figures: store the figure + locator only
  basis               text,                             -- terms URL, licence code or review note
  reviewed_by         uuid REFERENCES core.app_users,
  reviewed_at         timestamptz,
  review_due_at       date
);

-- R14. Freshness and contract metadata on datasets ----------------------
ALTER TABLE catalog.source_datasets
  ADD COLUMN release_lag_days   int,                    -- usual gap between period end and publication
  ADD COLUMN freshness_sla_days int,                    -- stale when no new release within this many days
  ADD COLUMN release_calendar_url text,
  ADD COLUMN contract_version   text NOT NULL DEFAULT '0.1';

-- R3. Which indicator each dataset reports, and how comparable it is -----
CREATE TABLE catalog.dataset_indicator_map (
  dataset_id          uuid NOT NULL REFERENCES catalog.source_datasets ON DELETE CASCADE,
  indicator_id        uuid NOT NULL REFERENCES ref.indicators,
  source_series_code  text,                             -- e.g. WB IS.SHP.GOOD.TU, a Customs table code
  definition_note     text NOT NULL,                    -- what the source actually measures
  basis               text,                             -- FOB, CIF, GMV incl. travel, 5 platforms only ...
  comparability_group text NOT NULL,                    -- same group = directly comparable
  expected_gap_note   text,                             -- known reason two groups differ
  valid_from          date,
  valid_to            date,
  PRIMARY KEY (dataset_id, indicator_id)
);

-- R4 + R11. Evidence: secondary citation and redaction -------------------
ALTER TABLE evidence.evidence_items
  ADD COLUMN origin_publisher    text,                  -- who produced the figure (e.g. the report publisher)
  ADD COLUMN origin_title        text,
  ADD COLUMN origin_url          text,
  ADD COLUMN origin_published_at date,
  ADD COLUMN origin_locator      jsonb,                 -- page/table in the original, if known
  ADD COLUMN citation_hop        smallint NOT NULL DEFAULT 0 CHECK (citation_hop BETWEEN 0 AND 3),  -- 0 = we read the original
  ADD COLUMN redacted_at         timestamptz,
  ADD COLUMN redaction_reason    text CHECK (redaction_reason IN ('personal_data_erasure','licence_withdrawn','legal_hold_release','error'));

-- Immutability now allows exactly one change: redaction of the excerpt.
CREATE OR REPLACE FUNCTION evidence.forbid_update() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF OLD.redacted_at IS NULL AND NEW.redacted_at IS NOT NULL
     AND NEW.redaction_reason IS NOT NULL AND NEW.quote_excerpt IS NULL
     AND (to_jsonb(NEW) - 'quote_excerpt' - 'redacted_at' - 'redaction_reason')
       = (to_jsonb(OLD) - 'quote_excerpt' - 'redacted_at' - 'redaction_reason') THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'evidence_items is append-only; only redaction is allowed (evidence_id=%)', OLD.evidence_id;
END $$;

-- R2 + R4. Insert-time checks on evidence --------------------------------
CREATE FUNCTION evidence.check_insert() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE r catalog.dataset_rights%ROWTYPE; ret catalog.content_retention; maxlen int;
BEGIN
  SELECT * INTO r FROM catalog.dataset_rights WHERE dataset_id = NEW.dataset_id;
  SELECT content_retention INTO ret FROM catalog.source_datasets WHERE dataset_id = NEW.dataset_id;
  maxlen := COALESCE(r.excerpt_max_chars, 300);
  IF NEW.quote_excerpt IS NOT NULL THEN
    IF ret = 'metadata_only' OR r.may_quote IS FALSE THEN
      RAISE EXCEPTION 'dataset % does not allow excerpts', NEW.dataset_id;
    END IF;
    IF length(NEW.quote_excerpt) > maxlen THEN
      RAISE EXCEPTION 'excerpt is % chars, limit is % for dataset %', length(NEW.quote_excerpt), maxlen, NEW.dataset_id;
    END IF;
  END IF;
  IF r.cite_only AND NEW.origin_publisher IS NULL THEN
    RAISE EXCEPTION 'cite-only dataset %: evidence needs origin_publisher', NEW.dataset_id;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER evidence_items_check_insert BEFORE INSERT ON evidence.evidence_items
  FOR EACH ROW EXECUTE FUNCTION evidence.check_insert();

-- R2. Retention on chunks: metadata_only stores no text, excerpt_only stores short text.
CREATE FUNCTION doc.check_chunk_retention() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE ret catalog.content_retention; maxlen int;
BEGIN
  SELECT v.content_retention, COALESCE(r.excerpt_max_chars, 300) INTO ret, maxlen
  FROM doc.document_versions v
  JOIN doc.documents d ON d.document_id = v.document_id
  LEFT JOIN catalog.dataset_rights r ON r.dataset_id = d.dataset_id
  WHERE v.version_id = NEW.version_id;
  IF ret = 'metadata_only' AND NEW.text IS NOT NULL THEN
    RAISE EXCEPTION 'metadata_only version %: chunk text must be NULL', NEW.version_id;
  ELSIF ret = 'excerpt_only' AND length(NEW.text) > maxlen THEN
    RAISE EXCEPTION 'excerpt_only version %: chunk text % chars > %', NEW.version_id, length(NEW.text), maxlen;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER document_chunks_retention BEFORE INSERT OR UPDATE OF text ON doc.document_chunks
  FOR EACH ROW EXECUTE FUNCTION doc.check_chunk_retention();

-- R5. Views must respect RLS of the caller; observations carry tenant -----
ALTER VIEW obs.v_latest_observations       SET (security_invoker = on);
ALTER VIEW obs.v_multi_source_observations SET (security_invoker = on);
ALTER VIEW research.v_run_citation_quality SET (security_invoker = on);

ALTER TABLE obs.indicator_observations ADD COLUMN tenant_id uuid REFERENCES core.tenants;  -- NULL = shared
ALTER TABLE obs.indicator_observations ENABLE ROW LEVEL SECURITY;
CREATE POLICY indicator_obs_tenant ON obs.indicator_observations
  USING (tenant_id IS NULL OR tenant_id = core.current_tenant());
ALTER TABLE catalog.source_datasets ENABLE ROW LEVEL SECURITY;
CREATE POLICY source_datasets_tenant ON catalog.source_datasets
  USING (tenant_id IS NULL OR tenant_id = core.current_tenant());
-- Note: policies on a partitioned parent apply only when queried through the parent.
-- The app role gets no privileges on partitions; the ingest role keeps BYPASSRLS.

-- R3. Multi-source comparison limited to comparable definitions ----------
CREATE VIEW obs.v_comparable_multi_source WITH (security_invoker = on) AS
SELECT i.indicator_code, g.code AS geo_code, o.period_start, o.period_end,
       o.facility_id, o.company_id, o.dimensions, m.comparability_group,
       count(DISTINCT o.dataset_id) AS n_sources,
       min(o.value) AS min_value, max(o.value) AS max_value,
       CASE WHEN min(o.value) > 0 THEN max(o.value) / min(o.value) - 1 END AS rel_spread,
       array_agg(DISTINCT d.dataset_code) AS datasets
FROM obs.indicator_observations o
JOIN catalog.dataset_indicator_map m ON m.dataset_id = o.dataset_id AND m.indicator_id = o.indicator_id
JOIN ref.indicators i ON i.indicator_id = o.indicator_id
JOIN ref.geographies g ON g.geo_id = o.geo_id
JOIN catalog.source_datasets d ON d.dataset_id = o.dataset_id
WHERE o.is_latest AND d.license_status = 'APPROVED'
GROUP BY 1,2,3,4,5,6,7,8
HAVING count(DISTINCT o.dataset_id) > 1;

-- R6. Keep Qdrant in step with Postgres ---------------------------------
CREATE TABLE ops.index_outbox (
  outbox_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  op            text NOT NULL CHECK (op IN ('upsert','delete','update_payload')),
  version_id    uuid REFERENCES doc.document_versions ON DELETE SET NULL,
  chunk_ids     uuid[],
  reason        text NOT NULL CHECK (reason IN ('new_version','licence_change','retention_change','erasure','reembed')),
  payload_patch jsonb,
  created_at    timestamptz NOT NULL DEFAULT now(),
  processed_at  timestamptz,
  attempts      int NOT NULL DEFAULT 0,
  last_error    text
);
CREATE INDEX index_outbox_pending_ix ON ops.index_outbox (created_at) WHERE processed_at IS NULL;

CREATE FUNCTION catalog.enqueue_reindex_on_rights_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.license_status IS DISTINCT FROM OLD.license_status
     OR NEW.content_retention IS DISTINCT FROM OLD.content_retention THEN
    INSERT INTO ops.index_outbox (op, version_id, reason, payload_patch)
    SELECT 'update_payload', v.version_id,
           CASE WHEN NEW.license_status IS DISTINCT FROM OLD.license_status
                THEN 'licence_change' ELSE 'retention_change' END,
           jsonb_build_object('license_status', NEW.license_status,
                              'content_retention', NEW.content_retention)
    FROM doc.documents d
    JOIN doc.document_versions v ON v.document_id = d.document_id
    WHERE d.dataset_id = NEW.dataset_id AND v.is_current;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER source_datasets_rights_change AFTER UPDATE OF license_status, content_retention
  ON catalog.source_datasets FOR EACH ROW EXECUTE FUNCTION catalog.enqueue_reindex_on_rights_change();

-- R7. As-of reads for a pinned research run ------------------------------
CREATE FUNCTION research.pinned_observations(p_run_id uuid)
RETURNS TABLE (observation_id uuid, dataset_id uuid, indicator_id uuid, geo_id uuid,
               class_id uuid, facility_id uuid, company_id uuid, dimensions jsonb,
               period_start date, period_end date, value numeric, unit_code text,
               release_id uuid, release_date date, revision_no int)
LANGUAGE sql STABLE AS $$
  SELECT DISTINCT ON (o.dataset_id, o.indicator_id, o.geo_id, o.class_id, o.facility_id,
                      o.company_id, o.dimensions_hash, o.period_start, o.period_end)
         o.observation_id, o.dataset_id, o.indicator_id, o.geo_id, o.class_id, o.facility_id,
         o.company_id, o.dimensions, o.period_start, o.period_end, o.value, o.unit_code,
         r.release_id, r.release_date, o.revision_no
  FROM research.research_run_data_pins p
  JOIN obs.dataset_releases r ON r.dataset_id = p.dataset_id
   AND r.release_date <= p.as_of::date
   AND (p.release_id IS NULL OR r.release_date <=
        (SELECT pr.release_date FROM obs.dataset_releases pr WHERE pr.release_id = p.release_id))
  JOIN obs.indicator_observations o ON o.release_id = r.release_id
  WHERE p.run_id = p_run_id
  ORDER BY o.dataset_id, o.indicator_id, o.geo_id, o.class_id, o.facility_id, o.company_id,
           o.dimensions_hash, o.period_start, o.period_end, r.release_date DESC, o.revision_no DESC
$$;

-- R8. More than one "latest" row for the same grain ----------------------
CREATE VIEW obs.v_latest_conflicts WITH (security_invoker = on) AS
SELECT dataset_id, indicator_id, geo_id, class_id, facility_id, company_id, dimensions_hash,
       period_start, period_end, count(*) AS latest_rows
FROM obs.indicator_observations
WHERE is_latest
GROUP BY 1,2,3,4,5,6,7,8,9
HAVING count(*) > 1;

-- R9. Lineage of derived values ------------------------------------------
CREATE TABLE obs.derivation_inputs (
  derived_observation_id uuid NOT NULL,
  derived_period_start   date NOT NULL,
  input_observation_id   uuid NOT NULL,
  input_period_start     date NOT NULL,
  method        text NOT NULL CHECK (method IN ('crosswalk','sum','ratio','growth','share','model')),
  weight        numeric(12,6),
  params        jsonb NOT NULL DEFAULT '{}',          -- {"crosswalk":"VN_ADMIN_2004->2025","model":"tam_v1"}
  created_at    timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (derived_observation_id, input_observation_id),
  FOREIGN KEY (derived_observation_id, derived_period_start)
    REFERENCES obs.indicator_observations (observation_id, period_start),
  FOREIGN KEY (input_observation_id, input_period_start)
    REFERENCES obs.indicator_observations (observation_id, period_start),
  CHECK (derived_observation_id <> input_observation_id)
);

-- R10. Evidence whose target row no longer exists ------------------------
CREATE VIEW evidence.v_dangling_evidence WITH (security_invoker = on) AS
SELECT e.evidence_id, e.kind, e.target_id, e.dataset_id
FROM evidence.evidence_items e
WHERE (e.kind = 'observation' AND NOT EXISTS
        (SELECT 1 FROM obs.indicator_observations o WHERE o.observation_id = e.target_id))
   OR (e.kind = 'chunk' AND NOT EXISTS
        (SELECT 1 FROM doc.document_chunks c WHERE c.chunk_id = e.target_id))
   OR (e.kind = 'trade_flow' AND NOT EXISTS
        (SELECT 1 FROM obs.trade_flows t WHERE t.flow_id = e.target_id))
   OR (e.kind = 'company_financial' AND NOT EXISTS
        (SELECT 1 FROM obs.company_financials f WHERE f.fin_id = e.target_id))
   OR (e.kind = 'company_event' AND NOT EXISTS
        (SELECT 1 FROM obs.company_events ce WHERE ce.event_id = e.target_id))
   OR (e.kind = 'table_cell' AND NOT EXISTS
        (SELECT 1 FROM doc.extracted_tables x WHERE x.table_id = e.target_id))
   OR (e.kind = 'raw_asset' AND NOT EXISTS
        (SELECT 1 FROM ingest.raw_assets a WHERE a.raw_asset_id = e.target_id));

-- R12. Verification history per claim and round --------------------------
CREATE TABLE research.claim_checks (
  check_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  claim_id     uuid NOT NULL REFERENCES research.claims ON DELETE CASCADE,
  evidence_id  uuid REFERENCES evidence.evidence_items,
  round_no     smallint NOT NULL CHECK (round_no BETWEEN 0 AND 2),
  check_type   text NOT NULL CHECK (check_type IN ('id_integrity','tenant_scope','licence','period_match',
                                                   'geo_match','unit_match','definition_match',
                                                   'number_crosscheck','llm_support')),
  result       text NOT NULL CHECK (result IN ('pass','fail','supported','partial','unsupported','contradicted','skipped')),
  judge        text NOT NULL,                         -- rule:<name>, llm:<model>@<version>, user:<id>
  rationale    text,
  trace_id     text,
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON research.claim_checks (claim_id, round_no);

-- R13. Entity merges and resolution candidates ----------------------------
CREATE TABLE entity.company_merges (
  merged_company_id   uuid PRIMARY KEY REFERENCES entity.companies,
  survivor_company_id uuid NOT NULL REFERENCES entity.companies,
  reason       text NOT NULL,                         -- same tax_code, rebrand, acquisition, duplicate
  evidence_id  uuid REFERENCES evidence.evidence_items,
  decided_by   text NOT NULL,                         -- rule:<name> or user:<id>
  decided_at   timestamptz NOT NULL DEFAULT now(),
  CHECK (merged_company_id <> survivor_company_id)
);
ALTER TABLE entity.entity_resolution_candidates
  ADD COLUMN mention_type text NOT NULL DEFAULT 'company'
    CHECK (mention_type IN ('company','brand','platform','facility','product')),
  ADD COLUMN facility_id  uuid REFERENCES ref.facilities,
  ADD COLUMN raw_asset_id uuid REFERENCES ingest.raw_assets,
  ADD COLUMN proposed_by  text;                       -- pipeline:<step> or agent:<role>

-- R15. Declared data-quality rules -------------------------------------
CREATE TABLE catalog.dq_rules (
  rule_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  dataset_id   uuid REFERENCES catalog.source_datasets ON DELETE CASCADE,  -- NULL = applies to all
  check_code   text NOT NULL,
  severity     ingest.dq_outcome NOT NULL DEFAULT 'fail' CHECK (severity IN ('warn','fail')),
  params       jsonb NOT NULL DEFAULT '{}',
  rule_version int NOT NULL DEFAULT 1,
  is_active    boolean NOT NULL DEFAULT true,
  description  text,
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX dq_rules_uq ON catalog.dq_rules
  (COALESCE(dataset_id, '00000000-0000-0000-0000-000000000000'::uuid), check_code, rule_version);
ALTER TABLE ingest.dq_results ADD COLUMN rule_id uuid REFERENCES catalog.dq_rules;

INSERT INTO catalog.dq_rules (dataset_id, check_code, severity, params, description) VALUES
 (NULL, 'unit_present',         'fail', '{}', 'Every numeric observation has a unit'),
 (NULL, 'period_valid',         'fail', '{}', 'period_end >= period_start and matches frequency'),
 (NULL, 'provenance',           'fail', '{}', 'Every row links to a raw asset and release'),
 (NULL, 'one_latest_per_grain', 'fail', '{}', 'obs.v_latest_conflicts returns no rows for the dataset'),
 (NULL, 'row_count_band',       'warn', '{"max_change_pct":30}', 'Rows per release within +/-30% of previous release'),
 (NULL, 'revision_jump',        'warn', '{"max_change_pct":10}', 'Revised value moves less than 10% from prior revision');

-- R16. Cost attribution for ingestion and traces --------------------------
ALTER TABLE ops.llm_usage
  ADD COLUMN ingestion_run_id uuid REFERENCES ingest.ingestion_runs,
  ADD COLUMN trace_id text;

-- R14. Freshness view -----------------------------------------------------
CREATE VIEW ops.v_dataset_freshness WITH (security_invoker = on) AS
SELECT d.dataset_code, d.frequency, d.freshness_sla_days, d.license_status,
       max(r.release_date) AS last_release_date,
       (SELECT max(ir.finished_at) FROM ingest.ingestion_runs ir
          JOIN ingest.ingestion_jobs j ON j.job_id = ir.job_id
         WHERE j.dataset_id = d.dataset_id AND ir.state IN ('SUCCEEDED','PARTIAL_SUCCESS')) AS last_success_at,
       CASE WHEN d.freshness_sla_days IS NULL THEN NULL
            ELSE COALESCE(current_date - max(r.release_date) > d.freshness_sla_days, true) END AS is_stale
FROM catalog.source_datasets d
LEFT JOIN obs.dataset_releases r ON r.dataset_id = d.dataset_id
GROUP BY d.dataset_id, d.dataset_code, d.frequency, d.freshness_sla_days, d.license_status;

-- R17. Parsed zone --------------------------------------------------------
CREATE TABLE ingest.parsed_artifacts (
  parsed_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  raw_asset_id   uuid NOT NULL REFERENCES ingest.raw_assets,
  parser         text NOT NULL,                       -- docling, pymupdf, openpyxl, trafilatura
  parser_version text NOT NULL,
  object_key     text NOT NULL UNIQUE,                -- parsed/{source}/{dataset}/{raw_asset_id}/{parser}@{version}.parquet
  format         text NOT NULL CHECK (format IN ('parquet','jsonl','json')),
  row_count      int,
  created_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (raw_asset_id, parser, parser_version)
);
