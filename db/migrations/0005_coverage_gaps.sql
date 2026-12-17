-- =====================================================================
-- Migration 0005: tables the coverage audit found missing.
-- Draft by Claude, 2026-12-17, for the project owner to review.
--
--   G1  ref.fx_rates + ref.fx_convert()       compare VND and USD figures
--   G2  ref.metric_definitions                  semantic layer / metric engine
--   G3  obs.estimate_methods                    market size and share estimates
--   G4  entity.company_relationships,           Competitor agent, entity graph
--       entity.competitor_sets(+_members)
--   G5  obs.review_aggregates,                  Customer agent (voice of customer)
--       doc.review_excerpts
--   G6  catalog.personal_data_register          Law 91/2025 + Decree 356/2025
--   G7  schema eval: golden questions, runs,    golden set and RAGAS scores
--       results, summary view
--
-- Rules carried over from 0001-0004: tenant rows use core.current_tenant()
-- and RLS; views are security_invoker; agents only PROPOSE relationships,
-- a person or the ingest pipeline approves them.
-- =====================================================================

-- More currencies for trade partners (FX needs them as units) -----------
INSERT INTO ref.units (unit_code, name_vi, quantity_kind) VALUES
 ('EUR','Euro','currency'), ('CNY','Nhân dân tệ','currency'), ('JPY','Yên Nhật','currency'),
 ('KRW','Won Hàn Quốc','currency'), ('THB','Baht Thái','currency'), ('SGD','Đô la Singapore','currency'),
 ('GBP','Bảng Anh','currency'), ('AUD','Đô la Úc','currency')
ON CONFLICT (unit_code) DO NOTHING;

-- G1. Exchange rates ---------------------------------------------------
-- One row = how many quote_currency units buy 1 base_currency unit,
-- for one period, from one dataset. Keep each source's rate type apart:
-- an annual average (World Bank) is not a central rate (State Bank of Viet Nam).
CREATE TABLE ref.fx_rates (
  fx_rate_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  base_currency  text NOT NULL REFERENCES ref.units,   -- USD
  quote_currency text NOT NULL REFERENCES ref.units,   -- VND
  rate_type      text NOT NULL CHECK (rate_type IN
                   ('central','period_average','end_of_period','buy_cash','buy_transfer','sell')),
  frequency      text NOT NULL CHECK (frequency IN ('D','M','Q','Y')),
  period_start   date NOT NULL,
  period_end     date NOT NULL,
  rate           numeric(24,10) NOT NULL CHECK (rate > 0),
  dataset_id     uuid NOT NULL REFERENCES catalog.source_datasets,
  release_id     uuid REFERENCES obs.dataset_releases,
  raw_asset_id   uuid REFERENCES ingest.raw_assets,
  loaded_at      timestamptz NOT NULL DEFAULT now(),
  CHECK (base_currency <> quote_currency),
  CHECK (period_end >= period_start),
  UNIQUE (dataset_id, base_currency, quote_currency, rate_type, frequency, period_start)
);
CREATE INDEX fx_rates_lookup_ix ON ref.fx_rates (base_currency, quote_currency, frequency, period_start);

-- Both currencies must be currencies.
CREATE FUNCTION ref.check_fx_currencies() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF (SELECT count(*) FROM ref.units
      WHERE unit_code IN (NEW.base_currency, NEW.quote_currency) AND quantity_kind = 'currency') <> 2 THEN
    RAISE EXCEPTION 'fx_rates: % and % must both be currency units', NEW.base_currency, NEW.quote_currency;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER fx_rates_currencies BEFORE INSERT OR UPDATE ON ref.fx_rates
  FOR EACH ROW EXECUTE FUNCTION ref.check_fx_currencies();

-- Convert an amount using the rate whose period covers the date, preferring
-- the frequency and rate type asked for. Uses the inverse pair when only that
-- exists. Returns NULL when no rate covers the date (never guesses).
CREATE FUNCTION ref.fx_convert(p_amount numeric, p_from text, p_to text, p_on date,
                               p_frequency text DEFAULT 'Y', p_rate_type text DEFAULT 'period_average')
RETURNS numeric LANGUAGE sql STABLE AS $$
  SELECT CASE WHEN p_from = p_to THEN p_amount ELSE (
    SELECT CASE WHEN r.base_currency = p_from THEN p_amount * r.rate ELSE p_amount / r.rate END
    FROM ref.fx_rates r
    WHERE ((r.base_currency = p_from AND r.quote_currency = p_to)
        OR (r.base_currency = p_to AND r.quote_currency = p_from))
      AND p_on BETWEEN r.period_start AND r.period_end
      AND r.frequency = p_frequency AND r.rate_type = p_rate_type
    ORDER BY (r.base_currency = p_from) DESC, r.loaded_at DESC
    LIMIT 1) END
$$;

-- G2. Metric definitions (one meaning, one formula, versioned) -----------
CREATE TABLE ref.metric_definitions (
  metric_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  metric_code    text NOT NULL,                     -- EXPORT_VALUE_YOY, MARKET_SHARE_REVENUE
  version        int NOT NULL DEFAULT 1,
  name_en        text NOT NULL,
  name_vi        text,
  definition     text NOT NULL,                     -- what it means, in words
  formula        text NOT NULL,                     -- e.g. 'EXPORT_VALUE[t] / EXPORT_VALUE[t-12] - 1'
  input_indicator_codes text[] NOT NULL DEFAULT '{}',
  indicator_id   uuid REFERENCES ref.indicators,    -- set when the result is stored as an indicator
  unit_code      text NOT NULL REFERENCES ref.units,
  aggregation    text NOT NULL CHECK (aggregation IN ('sum','avg','weighted_avg','ratio_of_sums','last','min','max','none')),
  time_grain     text[] NOT NULL DEFAULT '{}',      -- {'M','Q','Y'} periods it may be shown at
  allowed_dimensions text[] NOT NULL DEFAULT '{}',  -- {'geo','hs','partner','channel'}
  is_additive    boolean NOT NULL,
  owner          text,
  status         text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','approved','retired')),
  valid_from     date NOT NULL DEFAULT current_date,
  valid_to       date,
  created_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (metric_code, version)
);
CREATE UNIQUE INDEX metric_one_approved_uq ON ref.metric_definitions (metric_code) WHERE status = 'approved';

-- G3. Estimates: the value stays in obs.indicator_observations (is_estimate),
-- its inputs in obs.derivation_inputs; this table holds the method and range.
CREATE TABLE obs.estimate_methods (
  observation_id uuid NOT NULL,
  period_start   date NOT NULL,
  method         text NOT NULL CHECK (method IN ('top_down','bottom_up','triangulation','analog','third_party_cited','model')),
  value_low      numeric(30,6),
  value_high     numeric(30,6),
  assumptions    jsonb NOT NULL DEFAULT '[]',       -- [{"name":"cafe_count","value":..,"source":"..."}]
  sensitivity    jsonb,                             -- which assumption moves the result most
  metric_id      uuid REFERENCES ref.metric_definitions,
  run_id         uuid REFERENCES research.research_runs,
  claim_id       uuid REFERENCES research.claims,
  status         text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed','reviewed','rejected')),
  reviewed_by    uuid REFERENCES core.app_users,
  created_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (observation_id, period_start),
  FOREIGN KEY (observation_id, period_start) REFERENCES obs.indicator_observations (observation_id, period_start),
  CHECK (value_low IS NULL OR value_high IS NULL OR value_low <= value_high)
);

CREATE FUNCTION obs.check_estimate_flag() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM obs.indicator_observations
                 WHERE observation_id = NEW.observation_id AND period_start = NEW.period_start AND is_estimate) THEN
    RAISE EXCEPTION 'estimate_methods: observation % is not marked is_estimate', NEW.observation_id;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER estimate_methods_flag BEFORE INSERT OR UPDATE ON obs.estimate_methods
  FOR EACH ROW EXECUTE FUNCTION obs.check_estimate_flag();

-- G4. Company relationships and competitor sets ------------------------
CREATE TABLE entity.company_relationships (
  relationship_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  from_company_id uuid NOT NULL REFERENCES entity.companies ON DELETE CASCADE,
  to_company_id   uuid NOT NULL REFERENCES entity.companies ON DELETE CASCADE,
  relation_type   text NOT NULL CHECK (relation_type IN
                    ('competitor','supplier_of','customer_of','distributor_of','subsidiary_of',
                     'owns_brand','joint_venture','sells_on_platform','logistics_partner','partner')),
  class_id        uuid REFERENCES ref.classification_codes,   -- market the link is about
  geo_id          uuid REFERENCES ref.geographies,
  valid_from      date,
  valid_to        date,
  basis           text NOT NULL CHECK (basis IN ('source_stated','analyst','agent_inferred')),
  confidence      numeric(4,3) CHECK (confidence BETWEEN 0 AND 1),
  evidence_id     uuid REFERENCES evidence.evidence_items,
  status          text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed','approved','rejected')),
  proposed_by_run_id uuid REFERENCES research.research_runs,
  tenant_id       uuid REFERENCES core.tenants,               -- NULL = shared
  created_at      timestamptz NOT NULL DEFAULT now(),
  CHECK (from_company_id <> to_company_id),
  CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from),
  -- an approved link needs evidence unless an analyst asserted it
  CHECK (status <> 'approved' OR evidence_id IS NOT NULL OR basis = 'analyst')
);
CREATE UNIQUE INDEX company_rel_uq ON entity.company_relationships
  (from_company_id, to_company_id, relation_type,
   COALESCE(class_id,'00000000-0000-0000-0000-000000000000'::uuid),
   COALESCE(geo_id,'00000000-0000-0000-0000-000000000000'::uuid),
   COALESCE(tenant_id,'00000000-0000-0000-0000-000000000000'::uuid))
  WHERE status <> 'rejected';
CREATE INDEX company_rel_to_ix ON entity.company_relationships (to_company_id, relation_type);
ALTER TABLE entity.company_relationships ENABLE ROW LEVEL SECURITY;
CREATE POLICY company_rel_tenant ON entity.company_relationships
  USING (tenant_id IS NULL OR tenant_id = core.current_tenant());

CREATE TABLE entity.competitor_sets (
  set_id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code            text NOT NULL,
  name            text NOT NULL,
  focal_company_id uuid REFERENCES entity.companies,
  class_id        uuid REFERENCES ref.classification_codes,
  geo_id          uuid REFERENCES ref.geographies,
  rationale       text,
  tenant_id       uuid REFERENCES core.tenants,
  created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX competitor_sets_code_uq ON entity.competitor_sets
  (code, COALESCE(tenant_id,'00000000-0000-0000-0000-000000000000'::uuid));
ALTER TABLE entity.competitor_sets ENABLE ROW LEVEL SECURITY;
CREATE POLICY competitor_sets_tenant ON entity.competitor_sets
  USING (tenant_id IS NULL OR tenant_id = core.current_tenant());

CREATE TABLE entity.competitor_set_members (
  set_id          uuid NOT NULL REFERENCES entity.competitor_sets ON DELETE CASCADE,
  company_id      uuid NOT NULL REFERENCES entity.companies,
  role            text NOT NULL DEFAULT 'direct' CHECK (role IN ('direct','indirect','substitute','new_entrant')),
  evidence_id     uuid REFERENCES evidence.evidence_items,
  PRIMARY KEY (set_id, company_id)
);

-- G5. Voice of customer -------------------------------------------------
-- Reviews hold personal data, so the default is aggregates only. Excerpts are
-- short, scrubbed, carry no reviewer name, handle or exact time, and follow the
-- dataset's content_retention like document chunks.
CREATE TABLE obs.review_aggregates (
  aggregate_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  dataset_id      uuid NOT NULL REFERENCES catalog.source_datasets,
  release_id      uuid REFERENCES obs.dataset_releases,
  raw_asset_id    uuid NOT NULL REFERENCES ingest.raw_assets,
  platform        text NOT NULL,                    -- google_maps, shopee, tiki, survey_x
  subject_kind    text NOT NULL CHECK (subject_kind IN ('company','brand','facility','product','category')),
  company_id      uuid REFERENCES entity.companies,
  facility_id     uuid REFERENCES ref.facilities,
  class_id        uuid REFERENCES ref.classification_codes,
  product_label   text,
  geo_id          uuid REFERENCES ref.geographies,
  period_start    date NOT NULL,
  period_end      date NOT NULL,
  review_count    int NOT NULL CHECK (review_count >= 0),
  rating_avg      numeric(4,3),
  rating_scale_max smallint NOT NULL DEFAULT 5,
  rating_dist     jsonb,                            -- {"1":12,"2":5,...}
  share_positive  numeric(5,4),
  share_negative  numeric(5,4),
  top_topics      jsonb NOT NULL DEFAULT '[]',      -- [{"topic":"price","share":0.31,"sentiment":-0.2}]
  method          text,                             -- how sentiment and topics were scored
  tenant_id       uuid REFERENCES core.tenants,
  loaded_at       timestamptz NOT NULL DEFAULT now(),
  CHECK (period_end >= period_start),
  CHECK (rating_avg IS NULL OR (rating_avg >= 0 AND rating_avg <= rating_scale_max)),
  CHECK (company_id IS NOT NULL OR facility_id IS NOT NULL OR class_id IS NOT NULL OR product_label IS NOT NULL)
);
ALTER TABLE obs.review_aggregates ENABLE ROW LEVEL SECURITY;
CREATE POLICY review_aggregates_tenant ON obs.review_aggregates
  USING (tenant_id IS NULL OR tenant_id = core.current_tenant());

CREATE TABLE doc.review_excerpts (
  excerpt_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  aggregate_id    uuid NOT NULL REFERENCES obs.review_aggregates ON DELETE CASCADE,
  text            text NOT NULL CHECK (char_length(text) <= 300),
  rating          smallint,
  sentiment       numeric(4,3) CHECK (sentiment BETWEEN -1 AND 1),
  topic           text,
  posted_month    date CHECK (posted_month = date_trunc('month', posted_month)::date),
  language        char(2) NOT NULL DEFAULT 'vi',
  pii_scrubbed    boolean NOT NULL CHECK (pii_scrubbed),   -- must be scrubbed before insert
  evidence_id     uuid REFERENCES evidence.evidence_items,
  tenant_id       uuid REFERENCES core.tenants,
  created_at      timestamptz NOT NULL DEFAULT now(),
  -- crude last line of defence; the scrubber runs before this
  CHECK (text !~* '[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}' AND text !~ '(\+?84|0)[0-9 .-]{8,12}[0-9]')
);
ALTER TABLE doc.review_excerpts ENABLE ROW LEVEL SECURITY;
CREATE POLICY review_excerpts_tenant ON doc.review_excerpts
  USING (tenant_id IS NULL OR tenant_id = core.current_tenant());

CREATE FUNCTION doc.check_review_retention() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE ret catalog.content_retention;
BEGIN
  SELECT d.content_retention INTO ret
  FROM obs.review_aggregates a JOIN catalog.source_datasets d USING (dataset_id)
  WHERE a.aggregate_id = NEW.aggregate_id;
  IF ret = 'metadata_only' THEN
    RAISE EXCEPTION 'review_excerpts: dataset of aggregate % keeps metadata only', NEW.aggregate_id;
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER review_excerpts_retention BEFORE INSERT OR UPDATE ON doc.review_excerpts
  FOR EACH ROW EXECUTE FUNCTION doc.check_review_retention();

-- G6. Record of personal data processing (Law 91/2025, Decree 356/2025) ---
CREATE TABLE catalog.personal_data_register (
  register_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  dataset_id      uuid NOT NULL REFERENCES catalog.source_datasets,
  data_subjects   text[] NOT NULL,                  -- {'company_officers','reviewers'}
  data_categories text[] NOT NULL,                  -- {'full_name','job_title'}
  sensitive_data  boolean NOT NULL DEFAULT false,
  purpose         text NOT NULL,
  legal_basis     text NOT NULL,                    -- as assessed by a reviewer, not by the code
  minimisation    text,                             -- what is dropped or masked at ingest
  retention_days  int,
  cross_border_transfer boolean NOT NULL DEFAULT false,
  impact_assessment_ref text,
  reviewed_by     uuid REFERENCES core.app_users,
  reviewed_at     timestamptz,
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (dataset_id)
);

CREATE VIEW catalog.v_personal_data_gaps WITH (security_invoker = on) AS
SELECT d.dataset_code, d.license_status,
       CASE WHEN p.register_id IS NULL THEN 'no_register_entry'
            WHEN p.reviewed_at IS NULL THEN 'not_reviewed' END AS gap
FROM catalog.source_datasets d
LEFT JOIN catalog.personal_data_register p USING (dataset_id)
WHERE d.contains_personal_data AND (p.register_id IS NULL OR p.reviewed_at IS NULL);

-- G7. Evaluation ---------------------------------------------------------
CREATE SCHEMA eval;

CREATE TABLE eval.golden_questions (
  question_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  set_version     text NOT NULL,                    -- 'v0.1'
  code            text NOT NULL,                    -- 'EXP-01' (same codes as golden_set_draft.yaml)
  industry        text NOT NULL,                    -- export, maritime, fnb, ecommerce, cross
  question_text   text NOT NULL,
  question_type   text NOT NULL CHECK (question_type IN ('lookup','comparison','trend','estimate','synthesis','unanswerable')),
  expected_claims jsonb NOT NULL DEFAULT '[]',      -- [{"text":..,"type":"FACT","must_cite":["VN_CUSTOMS_..."]}]
  expected_datasets text[] NOT NULL DEFAULT '{}',
  difficulty      smallint CHECK (difficulty BETWEEN 1 AND 3),
  status          text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','approved','retired')),
  created_at      timestamptz NOT NULL DEFAULT now(),
  UNIQUE (set_version, code)
);

CREATE TABLE eval.eval_runs (
  eval_run_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  set_version     text NOT NULL,
  git_commit      text,
  graph_version   text,
  prompt_version  text,
  llm_model       text,
  embedding_model text,
  retriever_config jsonb NOT NULL DEFAULT '{}',     -- top_k, fusion, reranker
  judge_model     text,
  trace_provider  text,
  trace_root_id   text,
  started_at      timestamptz NOT NULL DEFAULT now(),
  finished_at     timestamptz,
  notes           text
);

CREATE TABLE eval.eval_results (
  eval_run_id     uuid NOT NULL REFERENCES eval.eval_runs ON DELETE CASCADE,
  question_id     uuid NOT NULL REFERENCES eval.golden_questions,
  research_run_id uuid REFERENCES research.research_runs,
  faithfulness    numeric(5,4),
  answer_relevancy numeric(5,4),
  context_precision numeric(5,4),
  context_recall  numeric(5,4),
  citation_accuracy numeric(5,4),
  claims_supported_ratio numeric(5,4),
  expected_claims_found  numeric(5,4),
  latency_ms      int,
  cost_usd        numeric(10,4),
  passed          boolean,
  error           text,
  detail          jsonb,
  PRIMARY KEY (eval_run_id, question_id)
);

CREATE VIEW eval.v_eval_summary WITH (security_invoker = on) AS
SELECT r.eval_run_id, r.set_version, r.git_commit, r.graph_version, r.llm_model, r.started_at,
       count(*) AS questions,
       count(*) FILTER (WHERE x.passed) AS passed,
       round(avg(x.faithfulness), 4) AS faithfulness,
       round(avg(x.answer_relevancy), 4) AS answer_relevancy,
       round(avg(x.context_precision), 4) AS context_precision,
       round(avg(x.context_recall), 4) AS context_recall,
       round(avg(x.citation_accuracy), 4) AS citation_accuracy,
       round(sum(x.cost_usd), 4) AS cost_usd,
       percentile_cont(0.95) WITHIN GROUP (ORDER BY x.latency_ms) AS latency_p95_ms
FROM eval.eval_runs r JOIN eval.eval_results x USING (eval_run_id)
GROUP BY r.eval_run_id;
