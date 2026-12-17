-- =====================================================================
-- Market Intelligence - Data Foundation schema (PostgreSQL 16)
-- Bản đề xuất của Claude để chủ dự án review, chưa phải quyết định đã chốt.
-- Ngày: 2026-12-16. Migration 0001.
--
-- Nguyên tắc:
--  * Raw bất biến (object storage), Postgres giữ metadata + dữ liệu đã chuẩn hóa.
--  * Mỗi con số và mỗi đoạn văn dùng trong báo cáo truy được về raw_asset qua evidence.
--  * Số liệu thống kê có vintage/revision; không ghi đè.
--  * Địa bàn và mã ngành có hiệu lực theo thời gian (63 -> 34 tỉnh, VSIC 2018 -> 2025).
--  * Dữ liệu dùng chung có tenant_id NULL; dữ liệu riêng của tenant bị chặn bằng RLS.
--  * Bảng checkpointer/store của LangGraph do thư viện tự tạo, không định nghĩa ở đây.
-- =====================================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;   -- gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS pg_trgm;    -- tìm tên công ty, chỉ tiêu gần đúng

CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS catalog;
CREATE SCHEMA IF NOT EXISTS ingest;
CREATE SCHEMA IF NOT EXISTS ref;
CREATE SCHEMA IF NOT EXISTS entity;
CREATE SCHEMA IF NOT EXISTS obs;
CREATE SCHEMA IF NOT EXISTS doc;
CREATE SCHEMA IF NOT EXISTS evidence;
CREATE SCHEMA IF NOT EXISTS research;
CREATE SCHEMA IF NOT EXISTS ops;

-- ---------------------------------------------------------------------
-- Kiểu liệt kê
-- ---------------------------------------------------------------------
CREATE TYPE catalog.license_status AS ENUM ('PENDING_REVIEW','APPROVED','RESTRICTED','REJECTED','EXPIRED');
CREATE TYPE catalog.content_retention AS ENUM ('full_text','excerpt_only','metadata_only');
CREATE TYPE catalog.access_method AS ENUM ('api','file','pxweb','rss','crawl','manual_upload','web_search');
CREATE TYPE catalog.sensitivity AS ENUM ('public','internal','confidential');
CREATE TYPE ingest.job_state AS ENUM ('PENDING','RUNNING','SUCCEEDED','PARTIAL_SUCCESS','RETRY_WAIT','FAILED','CANCELLED','QUARANTINED');
CREATE TYPE ingest.dq_outcome AS ENUM ('pass','warn','fail');
CREATE TYPE doc.injection_risk AS ENUM ('none','low','high');
CREATE TYPE evidence.evidence_kind AS ENUM ('observation','trade_flow','company_financial','company_event','chunk','table_cell','raw_asset');
CREATE TYPE research.claim_type AS ENUM ('FACT','ANALYSIS','ESTIMATE','ASSUMPTION','UNKNOWN');
CREATE TYPE research.support_level AS ENUM ('supported','partial','unsupported','contradicted','not_checked');
CREATE TYPE research.run_state AS ENUM ('DRAFT','PLANNING','AWAITING_APPROVAL','RUNNING','VERIFYING','AWAITING_REPORT_APPROVAL','COMPLETED','FAILED','CANCELLED','PAUSED_BUDGET');

-- ---------------------------------------------------------------------
-- core: tenant, người dùng
-- ---------------------------------------------------------------------
CREATE TABLE core.tenants (
  tenant_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code           text NOT NULL UNIQUE,
  name           text NOT NULL,
  data_region    text NOT NULL DEFAULT 'vn',
  monthly_budget_usd numeric(12,2),
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE core.app_users (
  user_id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  email          text NOT NULL UNIQUE,
  display_name   text,
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE core.tenant_memberships (
  tenant_id      uuid NOT NULL REFERENCES core.tenants,
  user_id        uuid NOT NULL REFERENCES core.app_users,
  role           text NOT NULL CHECK (role IN ('owner','analyst','approver','viewer')),
  PRIMARY KEY (tenant_id, user_id)
);

-- ---------------------------------------------------------------------
-- catalog: nguồn, dataset, license, chính sách truy cập
-- ---------------------------------------------------------------------
CREATE TABLE catalog.licenses (
  license_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code           text NOT NULL UNIQUE,              -- CC-BY-4.0, NSO-cite-source, ToS-restricted ...
  name           text NOT NULL,
  url            text,
  commercial_use boolean,
  redistribution boolean,
  attribution_text text,
  notes          text
);

CREATE TABLE catalog.data_sources (
  source_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_code    text NOT NULL UNIQUE,              -- NSO, WORLDBANK, UNCOMTRADE ...
  name           text NOT NULL,
  publisher      text,
  publisher_type text CHECK (publisher_type IN ('government','intergovernmental','listed_company','company','media','industry_body','commercial','tenant')),
  homepage_url   text,
  country_code   char(2),
  default_authority_score numeric(3,2) CHECK (default_authority_score BETWEEN 0 AND 1),
  is_active      boolean NOT NULL DEFAULT true,
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE catalog.source_datasets (
  dataset_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_id      uuid NOT NULL REFERENCES catalog.data_sources,
  dataset_code   text NOT NULL UNIQUE,              -- VN_STATS_PX, WB_VN_CORE ...
  name           text NOT NULL,
  description    text,
  access_method  catalog.access_method NOT NULL,
  endpoint       text,
  frequency      text CHECK (frequency IN ('daily','weekly','monthly','quarterly','annual','irregular','once')),
  schedule_cron  text,
  license_id     uuid REFERENCES catalog.licenses,
  license_status catalog.license_status NOT NULL DEFAULT 'PENDING_REVIEW',
  content_retention catalog.content_retention NOT NULL DEFAULT 'metadata_only',
  raw_ttl_days   int,                               -- NULL = giữ vô hạn
  contains_personal_data boolean NOT NULL DEFAULT false,
  sensitivity    catalog.sensitivity NOT NULL DEFAULT 'public',
  tenant_id      uuid REFERENCES core.tenants,      -- NULL = dùng chung
  owner_user_id  uuid REFERENCES core.app_users,
  registry_version text,                            -- commit của file registry YAML
  created_at     timestamptz NOT NULL DEFAULT now(),
  updated_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE catalog.dataset_fields (
  dataset_id     uuid NOT NULL REFERENCES catalog.source_datasets ON DELETE CASCADE,
  field_name     text NOT NULL,
  data_type      text NOT NULL,
  unit_code      text,
  is_required    boolean NOT NULL DEFAULT false,
  description    text,
  PRIMARY KEY (dataset_id, field_name)
);

CREATE TABLE catalog.access_policies (
  dataset_id     uuid PRIMARY KEY REFERENCES catalog.source_datasets ON DELETE CASCADE,
  allow_domains  text[] NOT NULL DEFAULT '{}',
  respect_robots boolean NOT NULL DEFAULT true,
  min_interval_s numeric(6,2) NOT NULL DEFAULT 5,
  daily_quota    int,
  user_agent     text NOT NULL DEFAULT 'MI-Research-Bot/0.1',
  max_bytes      bigint NOT NULL DEFAULT 52428800,
  robots_checked_at timestamptz,
  robots_allows  boolean
);

CREATE TABLE catalog.connector_configs (
  dataset_id     uuid PRIMARY KEY REFERENCES catalog.source_datasets ON DELETE CASCADE,
  connector_class text NOT NULL,                    -- module.path:ClassName
  config         jsonb NOT NULL DEFAULT '{}',       -- không chứa secret; secret ở vault
  secret_ref     text,
  version        int NOT NULL DEFAULT 1
);

CREATE TABLE catalog.license_reviews (
  review_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  dataset_id     uuid NOT NULL REFERENCES catalog.source_datasets,
  reviewed_by    uuid REFERENCES core.app_users,
  reviewed_at    timestamptz NOT NULL DEFAULT now(),
  decision       catalog.license_status NOT NULL,
  terms_url      text,
  terms_snapshot_asset_id uuid,                     -- FK thêm sau khi có ingest.raw_assets
  notes          text
);

-- ---------------------------------------------------------------------
-- ingest: job, run, raw asset, quarantine, DQ
-- ---------------------------------------------------------------------
CREATE TABLE ingest.ingestion_jobs (
  job_id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  dataset_id     uuid NOT NULL REFERENCES catalog.source_datasets,
  job_type       text NOT NULL CHECK (job_type IN ('incremental','backfill','manual','reprocess')),
  params         jsonb NOT NULL DEFAULT '{}',
  created_by     uuid REFERENCES core.app_users,
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ingest.ingestion_runs (
  run_id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  job_id         uuid NOT NULL REFERENCES ingest.ingestion_jobs,
  state          ingest.job_state NOT NULL DEFAULT 'PENDING',
  attempt        int NOT NULL DEFAULT 1,
  started_at     timestamptz,
  finished_at    timestamptz,
  next_retry_at  timestamptz,
  records_fetched int NOT NULL DEFAULT 0,
  records_loaded  int NOT NULL DEFAULT 0,
  records_quarantined int NOT NULL DEFAULT 0,
  error_code     text,
  error_detail   text,
  connector_version text,
  code_version   text
);
CREATE INDEX ON ingest.ingestion_runs (state, next_retry_at);

CREATE TABLE ingest.run_checkpoints (
  dataset_id     uuid NOT NULL REFERENCES catalog.source_datasets,
  scope_key      text NOT NULL DEFAULT '*',         -- vd. indicator code, HS code
  cursor         jsonb NOT NULL,                    -- watermark: lastupdated, etag, period ...
  run_id         uuid REFERENCES ingest.ingestion_runs,
  updated_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (dataset_id, scope_key)
);

CREATE TABLE ingest.raw_assets (
  raw_asset_id   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  dataset_id     uuid NOT NULL REFERENCES catalog.source_datasets,
  first_run_id   uuid REFERENCES ingest.ingestion_runs,
  object_key     text NOT NULL UNIQUE,              -- raw/{source}/{dataset}/{yyyy}/{mm}/{dd}/{run_id}/{file}
  sha256         char(64) NOT NULL,
  content_type   text,
  byte_size      bigint,
  source_url     text,
  canonical_url  text,
  http_status    int,
  etag           text,
  last_modified  text,
  fetched_at     timestamptz NOT NULL,
  expires_at     timestamptz,                       -- theo raw_ttl_days
  tenant_id      uuid REFERENCES core.tenants,
  legal_hold     boolean NOT NULL DEFAULT false,
  UNIQUE (dataset_id, sha256)
);
CREATE INDEX ON ingest.raw_assets (canonical_url);

ALTER TABLE catalog.license_reviews
  ADD CONSTRAINT license_reviews_terms_snapshot_fk
  FOREIGN KEY (terms_snapshot_asset_id) REFERENCES ingest.raw_assets;

CREATE TABLE ingest.raw_fetch_events (            -- mỗi lần gặp lại cùng nội dung
  event_id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  run_id         uuid NOT NULL REFERENCES ingest.ingestion_runs,
  raw_asset_id   uuid REFERENCES ingest.raw_assets,
  source_url     text,
  outcome        text NOT NULL CHECK (outcome IN ('new','unchanged','not_modified','blocked_by_policy','http_error')),
  http_status    int,
  fetched_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ingest.quarantine_records (
  quarantine_id  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id         uuid NOT NULL REFERENCES ingest.ingestion_runs,
  raw_asset_id   uuid REFERENCES ingest.raw_assets,
  reason_code    text NOT NULL,                     -- schema_mismatch, policy_block, injection_high ...
  detail         jsonb,
  status         text NOT NULL DEFAULT 'open' CHECK (status IN ('open','released','discarded','red_team_corpus')),
  resolved_by    uuid REFERENCES core.app_users,
  resolved_at    timestamptz,
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ingest.dq_results (
  dq_id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  run_id         uuid NOT NULL REFERENCES ingest.ingestion_runs,
  check_code     text NOT NULL,                     -- schema, key_unique, range, anomaly, ref_integrity, provenance
  outcome        ingest.dq_outcome NOT NULL,
  rows_checked   int,
  rows_failed    int,
  detail         jsonb,
  checked_at     timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- ref: địa bàn, phân ngành, đơn vị, chỉ tiêu
-- ---------------------------------------------------------------------
CREATE TABLE ref.geographies (
  geo_id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code_system    text NOT NULL,                     -- VN_ADMIN_2025, VN_ADMIN_2004, ISO3166
  code           text NOT NULL,                     -- '79' TP.HCM, '01' Hà Nội, 'VNM'
  name_vi        text NOT NULL,
  name_en        text,
  admin_level    smallint NOT NULL,                 -- 0 quốc gia, 1 tỉnh, 2 xã (cơ cấu 2 cấp từ 01/07/2025)
  parent_geo_id  uuid REFERENCES ref.geographies,
  valid_from     date NOT NULL,
  valid_to       date,                              -- NULL = còn hiệu lực
  legal_basis    text,                              -- QĐ 19/2025/QĐ-TTg, NQ 202/2025/QH15
  UNIQUE (code_system, code, valid_from)
);
CREATE INDEX ON ref.geographies USING gin (name_vi gin_trgm_ops);

CREATE TABLE ref.geography_crosswalk (           -- 63 tỉnh cũ -> 34 tỉnh mới
  from_geo_id    uuid NOT NULL REFERENCES ref.geographies,
  to_geo_id      uuid NOT NULL REFERENCES ref.geographies,
  weight         numeric(6,5) NOT NULL DEFAULT 1 CHECK (weight > 0 AND weight <= 1),
  method         text NOT NULL CHECK (method IN ('full_merge','split_population','split_area','manual')),
  legal_basis    text,
  PRIMARY KEY (from_geo_id, to_geo_id)
);

CREATE TABLE ref.classification_systems (
  system_code    text PRIMARY KEY,                  -- VSIC2018, VSIC2025, HS2022, ISIC4, COICOP2018
  name           text NOT NULL,
  valid_from     date,
  valid_to       date,
  legal_basis    text
);

CREATE TABLE ref.classification_codes (
  class_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  system_code    text NOT NULL REFERENCES ref.classification_systems,
  code           text NOT NULL,                     -- 5630, 0901, 2101
  name_vi        text,
  name_en        text,
  level          smallint,
  parent_class_id uuid REFERENCES ref.classification_codes,
  UNIQUE (system_code, code)
);

CREATE TABLE ref.classification_crosswalk (
  from_class_id  uuid NOT NULL REFERENCES ref.classification_codes,
  to_class_id    uuid NOT NULL REFERENCES ref.classification_codes,
  relation       text NOT NULL CHECK (relation IN ('1:1','1:n','n:1','n:m')),
  weight         numeric(6,5),
  PRIMARY KEY (from_class_id, to_class_id)
);

CREATE TABLE ref.units (
  unit_code      text PRIMARY KEY,                  -- VND, VND_BN, USD, PERSON, PCT, TONNE, INDEX_PREV_YEAR_100
  name_vi        text NOT NULL,
  quantity_kind  text NOT NULL,                     -- currency, count, ratio, mass, index
  base_unit_code text REFERENCES ref.units,
  factor_to_base numeric(30,10)
);

CREATE TABLE ref.indicators (
  indicator_id   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  indicator_code text NOT NULL UNIQUE,              -- RETAIL_FNB_REVENUE, CPI_EAT_OUT, POP_TOTAL ...
  name_vi        text NOT NULL,
  name_en        text,
  definition     text,
  default_unit_code text REFERENCES ref.units,
  is_additive    boolean NOT NULL,                  -- được phép cộng khi quy đổi địa bàn hay không
  topic          text,
  external_codes jsonb NOT NULL DEFAULT '{}'        -- {"WB":"SP.POP.TOTL","NSO_PX":"V0201"}
);
CREATE INDEX ON ref.indicators USING gin (name_vi gin_trgm_ops);

-- ---------------------------------------------------------------------
-- entity: công ty, định danh, sản phẩm
-- ---------------------------------------------------------------------
CREATE TABLE entity.companies (
  company_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  canonical_name text NOT NULL,
  legal_name     text,
  country_code   char(2) NOT NULL DEFAULT 'VN',
  hq_geo_id      uuid REFERENCES ref.geographies,
  parent_company_id uuid REFERENCES entity.companies,
  company_type   text CHECK (company_type IN ('listed','private','foreign','household_business','group','brand')),
  website        text,
  status         text NOT NULL DEFAULT 'active',
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON entity.companies USING gin (canonical_name gin_trgm_ops);

CREATE TABLE entity.company_identifiers (
  company_id     uuid NOT NULL REFERENCES entity.companies ON DELETE CASCADE,
  id_type        text NOT NULL CHECK (id_type IN ('tax_code','ticker','lei','registry_no','domain')),
  id_value       text NOT NULL,
  exchange       text,                              -- HOSE, HNX, UPCOM
  valid_from     date,
  valid_to       date,
  PRIMARY KEY (id_type, id_value)
);

CREATE TABLE entity.company_aliases (
  company_id     uuid NOT NULL REFERENCES entity.companies ON DELETE CASCADE,
  alias          text NOT NULL,
  alias_type     text NOT NULL DEFAULT 'brand',     -- brand, abbreviation, former_name
  PRIMARY KEY (company_id, alias)
);
CREATE INDEX ON entity.company_aliases USING gin (alias gin_trgm_ops);

CREATE TABLE entity.company_industry_links (
  company_id     uuid NOT NULL REFERENCES entity.companies ON DELETE CASCADE,
  class_id       uuid NOT NULL REFERENCES ref.classification_codes,
  is_primary     boolean NOT NULL DEFAULT false,
  source_evidence_id uuid,                          -- FK thêm sau evidence
  PRIMARY KEY (company_id, class_id)
);

CREATE TABLE entity.products_services (
  product_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  company_id     uuid NOT NULL REFERENCES entity.companies ON DELETE CASCADE,
  name           text NOT NULL,
  category       text,
  class_id       uuid REFERENCES ref.classification_codes,
  attributes     jsonb NOT NULL DEFAULT '{}'
);

CREATE TABLE entity.entity_resolution_candidates (
  candidate_id   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  mention_text   text NOT NULL,
  company_id     uuid REFERENCES entity.companies,
  score          numeric(4,3),
  method         text,                              -- exact_id, alias_trgm, llm
  status         text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','accepted','rejected')),
  context        jsonb,
  created_at     timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- obs: số liệu có cấu trúc, có vintage
-- ---------------------------------------------------------------------
CREATE TABLE obs.dataset_releases (
  release_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  dataset_id     uuid NOT NULL REFERENCES catalog.source_datasets,
  release_date   date NOT NULL,                     -- ngày nguồn công bố
  reference_period text,                            -- '2026-11', '2025'
  is_preliminary boolean NOT NULL DEFAULT false,
  raw_asset_id   uuid REFERENCES ingest.raw_assets,
  run_id         uuid REFERENCES ingest.ingestion_runs,
  notes          text,
  UNIQUE (dataset_id, release_date, reference_period)
);

CREATE TABLE obs.indicator_observations (
  observation_id uuid NOT NULL DEFAULT gen_random_uuid(),
  indicator_id   uuid NOT NULL REFERENCES ref.indicators,
  geo_id         uuid NOT NULL REFERENCES ref.geographies,
  class_id       uuid REFERENCES ref.classification_codes,   -- ngành/sản phẩm nếu có
  dimensions     jsonb NOT NULL DEFAULT '{}',       -- {"area":"urban","quintile":"Q5"}
  dimensions_hash text GENERATED ALWAYS AS (md5(dimensions::text)) STORED,
  period_start   date NOT NULL,
  period_end     date NOT NULL,
  frequency      text NOT NULL CHECK (frequency IN ('M','Q','Y','H','D')),
  value          numeric(30,6),
  value_status   text NOT NULL DEFAULT 'ok' CHECK (value_status IN ('ok','missing','confidential','not_applicable')),
  unit_code      text NOT NULL REFERENCES ref.units,
  is_estimate    boolean NOT NULL DEFAULT false,
  release_id     uuid NOT NULL REFERENCES obs.dataset_releases,
  revision_no    int NOT NULL DEFAULT 0,
  is_latest      boolean NOT NULL DEFAULT true,
  derived_from   text CHECK (derived_from IN ('crosswalk','calculation')),  -- NULL = số gốc
  raw_asset_id   uuid NOT NULL REFERENCES ingest.raw_assets,
  source_locator jsonb,                             -- {"sheet":"T3","row":12,"col":"E"}
  loaded_at      timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (observation_id, period_start),
  CHECK (period_end >= period_start)
) PARTITION BY RANGE (period_start);

CREATE TABLE obs.indicator_observations_p_hist PARTITION OF obs.indicator_observations FOR VALUES FROM ('1900-01-01') TO ('2020-01-01');
CREATE TABLE obs.indicator_observations_p2020 PARTITION OF obs.indicator_observations FOR VALUES FROM ('2020-01-01') TO ('2025-01-01');
CREATE TABLE obs.indicator_observations_p2025 PARTITION OF obs.indicator_observations FOR VALUES FROM ('2025-01-01') TO ('2030-01-01');
CREATE TABLE obs.indicator_observations_pdef PARTITION OF obs.indicator_observations DEFAULT;

-- Một grain ngữ nghĩa chỉ có một revision cho mỗi release.
CREATE UNIQUE INDEX indicator_obs_grain_uq ON obs.indicator_observations
  (indicator_id, geo_id, COALESCE(class_id,'00000000-0000-0000-0000-000000000000'::uuid),
   dimensions_hash, period_start, period_end, revision_no);
CREATE INDEX indicator_obs_latest_ix ON obs.indicator_observations (indicator_id, geo_id, period_start) WHERE is_latest;

CREATE TABLE obs.trade_flows (
  flow_id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  reporter_geo_id uuid NOT NULL REFERENCES ref.geographies,
  partner_geo_id uuid NOT NULL REFERENCES ref.geographies,
  flow_code      text NOT NULL CHECK (flow_code IN ('M','X','RM','RX')),
  class_id       uuid NOT NULL REFERENCES ref.classification_codes,  -- HS code với HS edition
  period_start   date NOT NULL,
  frequency      text NOT NULL CHECK (frequency IN ('M','Y')),
  trade_value_usd numeric(20,2),
  net_weight_kg  numeric(20,3),
  qty            numeric(20,3),
  qty_unit_code  text REFERENCES ref.units,
  release_id     uuid NOT NULL REFERENCES obs.dataset_releases,
  revision_no    int NOT NULL DEFAULT 0,
  is_latest      boolean NOT NULL DEFAULT true,
  raw_asset_id   uuid NOT NULL REFERENCES ingest.raw_assets,
  UNIQUE (reporter_geo_id, partner_geo_id, flow_code, class_id, period_start, frequency, revision_no)
);

CREATE TABLE obs.company_financials (
  fin_id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  company_id     uuid NOT NULL REFERENCES entity.companies,
  metric_code    text NOT NULL,                     -- net_revenue, store_count, gross_margin ...
  segment        text,                              -- 'Phuc Long', 'F&B'
  period_start   date NOT NULL,
  period_end     date NOT NULL,
  value          numeric(30,6),
  unit_code      text NOT NULL REFERENCES ref.units,
  is_audited     boolean,
  consolidation  text CHECK (consolidation IN ('consolidated','separate','segment')),
  release_id     uuid REFERENCES obs.dataset_releases,
  raw_asset_id   uuid NOT NULL REFERENCES ingest.raw_assets,
  source_locator jsonb,
  revision_no    int NOT NULL DEFAULT 0,
  UNIQUE (company_id, metric_code, segment, period_start, period_end, consolidation, revision_no)
);

CREATE TABLE obs.company_events (
  event_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  company_id     uuid NOT NULL REFERENCES entity.companies,
  event_type     text NOT NULL,                     -- store_open, store_close, m_and_a, price_change, launch
  event_date     date,
  geo_id         uuid REFERENCES ref.geographies,
  summary        text NOT NULL,                     -- tóm tắt do hệ thống viết, không copy nguyên văn
  attributes     jsonb NOT NULL DEFAULT '{}',
  raw_asset_id   uuid NOT NULL REFERENCES ingest.raw_assets,
  extracted_by   text,                              -- rule, llm:model@version
  confidence_note text,
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE obs.price_observations (
  price_obs_id   uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  company_id     uuid REFERENCES entity.companies,
  product_id     uuid REFERENCES entity.products_services,
  item_name      text NOT NULL,
  size_label     text,
  price          numeric(14,2) NOT NULL,
  currency       char(3) NOT NULL DEFAULT 'VND',
  geo_id         uuid REFERENCES ref.geographies,
  channel        text,                              -- in_store, website, delivery_app
  observed_at    timestamptz NOT NULL,
  raw_asset_id   uuid NOT NULL REFERENCES ingest.raw_assets
);

-- ---------------------------------------------------------------------
-- doc: tài liệu, phiên bản, chunk, bảng trích
-- ---------------------------------------------------------------------
CREATE TABLE doc.documents (
  document_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  dataset_id     uuid NOT NULL REFERENCES catalog.source_datasets,
  tenant_id      uuid REFERENCES core.tenants,      -- NULL = dùng chung
  canonical_url  text,
  title          text,
  doc_type       text CHECK (doc_type IN ('stat_report','press_release','annual_report','financial_statement','news','web_page','legal_text','internal','research_report')),
  publisher      text,
  language       char(2) NOT NULL DEFAULT 'vi',
  published_at   timestamptz,
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX documents_url_uq ON doc.documents (dataset_id, canonical_url) WHERE canonical_url IS NOT NULL;

CREATE TABLE doc.document_versions (
  version_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id    uuid NOT NULL REFERENCES doc.documents ON DELETE CASCADE,
  version_no     int NOT NULL,
  raw_asset_id   uuid NOT NULL REFERENCES ingest.raw_assets,
  content_retention catalog.content_retention NOT NULL,
  text_sha256    char(64),
  simhash        bigint,                            -- near-duplicate
  parser         text,                              -- docling@x, pymupdf@x, trafilatura@x
  ocr            boolean NOT NULL DEFAULT false,
  injection_risk doc.injection_risk NOT NULL DEFAULT 'none',
  page_count     int,
  is_current     boolean NOT NULL DEFAULT true,
  created_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (document_id, version_no)
);
CREATE UNIQUE INDEX document_versions_current_uq ON doc.document_versions (document_id) WHERE is_current;

CREATE TABLE doc.document_chunks (
  chunk_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),  -- cũng là Qdrant point id
  version_id     uuid NOT NULL REFERENCES doc.document_versions ON DELETE CASCADE,
  chunk_no       int NOT NULL,
  text           text,                              -- NULL khi metadata_only
  text_sha256    char(64) NOT NULL,
  token_count    int,
  page_from      int,
  page_to        int,
  section_path   text[],
  char_start     int,
  char_end       int,
  embedding_model text NOT NULL,                    -- BAAI/bge-m3@rev
  qdrant_collection text NOT NULL,
  indexed_at     timestamptz,
  UNIQUE (version_id, chunk_no)
);

CREATE TABLE doc.extracted_tables (
  table_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  version_id     uuid NOT NULL REFERENCES doc.document_versions ON DELETE CASCADE,
  page_no        int,
  caption        text,
  cells          jsonb NOT NULL,                    -- [[...],[...]]
  extractor      text,
  reviewed       boolean NOT NULL DEFAULT false
);

-- ---------------------------------------------------------------------
-- evidence: bằng chứng bất biến, quan hệ, độ tin cậy nguồn
-- ---------------------------------------------------------------------
CREATE TABLE evidence.evidence_items (
  evidence_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  kind           evidence.evidence_kind NOT NULL,
  target_id      uuid NOT NULL,                     -- observation_id, chunk_id, table_id ... theo kind
  target_period_start date,                         -- cần cho FK logic tới bảng partition
  raw_asset_id   uuid NOT NULL REFERENCES ingest.raw_assets,
  dataset_id     uuid NOT NULL REFERENCES catalog.source_datasets,
  locator        jsonb NOT NULL DEFAULT '{}',       -- {"page":4,"char":[120,380]} hoặc {"row":12,"col":"E"}
  quote_excerpt  text,                              -- tối đa ~300 ký tự, tôn trọng content_retention
  source_url     text,
  source_published_at timestamptz,
  retrieved_at   timestamptz NOT NULL,
  tenant_id      uuid REFERENCES core.tenants,
  content_hash   char(64) NOT NULL,                 -- hash của nội dung được trích để phát hiện đổi
  created_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (kind, target_id, content_hash)
);
CREATE INDEX ON evidence.evidence_items (raw_asset_id);

-- evidence là bất biến: chặn UPDATE nội dung
CREATE FUNCTION evidence.forbid_update() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'evidence_items is append-only (evidence_id=%)', OLD.evidence_id;
END $$;
CREATE TRIGGER evidence_items_immutable BEFORE UPDATE ON evidence.evidence_items
  FOR EACH ROW EXECUTE FUNCTION evidence.forbid_update();

ALTER TABLE entity.company_industry_links
  ADD CONSTRAINT company_industry_links_evidence_fk
  FOREIGN KEY (source_evidence_id) REFERENCES evidence.evidence_items;

CREATE TABLE evidence.evidence_relations (
  from_evidence_id uuid NOT NULL REFERENCES evidence.evidence_items,
  to_evidence_id   uuid NOT NULL REFERENCES evidence.evidence_items,
  relation       text NOT NULL CHECK (relation IN ('duplicates','corroborates','contradicts','supersedes','amends','replaces','derived_from')),
  detected_by    text,
  created_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (from_evidence_id, to_evidence_id, relation),
  CHECK (from_evidence_id <> to_evidence_id)
);

CREATE TABLE evidence.source_credibility_assessments (
  assessment_id  uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  dataset_id     uuid REFERENCES catalog.source_datasets,
  document_id    uuid REFERENCES doc.documents,
  rubric_version text NOT NULL,                     -- cred-v1: 35/20/20/15/10
  authority      numeric(3,2) CHECK (authority BETWEEN 0 AND 1),
  freshness      numeric(3,2) CHECK (freshness BETWEEN 0 AND 1),
  methodology    numeric(3,2) CHECK (methodology BETWEEN 0 AND 1),
  proximity      numeric(3,2) CHECK (proximity BETWEEN 0 AND 1),
  cross_validation numeric(3,2) CHECK (cross_validation BETWEEN 0 AND 1),
  total_score    numeric(4,3) NOT NULL,
  rationale      text,
  assessed_by    text NOT NULL,                     -- rule, llm:model, user:<id>
  assessed_at    timestamptz NOT NULL DEFAULT now(),
  CHECK (dataset_id IS NOT NULL OR document_id IS NOT NULL)
);

-- ---------------------------------------------------------------------
-- research: run, plan, task, trace, claim, verification, report
-- ---------------------------------------------------------------------
CREATE TABLE research.research_runs (
  run_id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL REFERENCES core.tenants,
  created_by     uuid NOT NULL REFERENCES core.app_users,
  question       text NOT NULL,
  scope          jsonb NOT NULL DEFAULT '{}',       -- {"industry":"VSIC2025:5630","geo":["79"],"horizon":"2027"}
  state          research.run_state NOT NULL DEFAULT 'DRAFT',
  langgraph_thread_id text UNIQUE,                  -- khóa sang checkpointer của LangGraph
  budget_usd     numeric(10,2),
  spent_usd      numeric(10,4) NOT NULL DEFAULT 0,
  trace_provider text,                              -- langsmith, langfuse
  trace_root_id  text,
  graph_version  text,
  prompt_version text,
  started_at     timestamptz,
  finished_at    timestamptz,
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE research.research_plans (
  plan_id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id         uuid NOT NULL REFERENCES research.research_runs ON DELETE CASCADE,
  version_no     int NOT NULL,
  plan           jsonb NOT NULL,                    -- danh sách sub-question, worker, tool budget
  status         text NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed','approved','rejected','superseded')),
  created_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (run_id, version_no)
);

CREATE TABLE research.research_tasks (
  task_id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id         uuid NOT NULL REFERENCES research.research_runs ON DELETE CASCADE,
  plan_id        uuid REFERENCES research.research_plans,
  parent_task_id uuid REFERENCES research.research_tasks,
  agent_role     text NOT NULL,                     -- planner, market, competitor, customer, opportunity_risk, verifier, writer
  objective      text NOT NULL,
  input          jsonb NOT NULL DEFAULT '{}',       -- ResearchTask contract
  output         jsonb,                             -- ResearchWorkerOutput contract
  status         text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','running','done','failed','retrying','skipped')),
  retry_count    smallint NOT NULL DEFAULT 0 CHECK (retry_count <= 2),
  started_at     timestamptz,
  finished_at    timestamptz
);

CREATE TABLE research.agent_steps (
  step_id        bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  task_id        uuid NOT NULL REFERENCES research.research_tasks ON DELETE CASCADE,
  step_no        int NOT NULL,
  node_name      text NOT NULL,
  trace_span_id  text,                              -- chi tiết nằm ở LangSmith/LangFuse
  summary        text,
  started_at     timestamptz NOT NULL DEFAULT now(),
  duration_ms    int
);

CREATE TABLE research.tool_calls (
  tool_call_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  step_id        bigint NOT NULL REFERENCES research.agent_steps ON DELETE CASCADE,
  tool_name      text NOT NULL,                     -- search_market_indicators, web_search, fetch_url ...
  mcp_server     text,
  arguments      jsonb,
  result_ref     jsonb,                             -- danh sách evidence_id / chunk_id trả về
  status         text NOT NULL CHECK (status IN ('ok','error','blocked','timeout')),
  blocked_reason text,                              -- license, injection, allowlist, budget
  latency_ms     int,
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE research.claims (
  claim_id       uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id         uuid NOT NULL REFERENCES research.research_runs ON DELETE CASCADE,
  task_id        uuid REFERENCES research.research_tasks,
  claim_type     research.claim_type NOT NULL,
  text           text NOT NULL,
  normalized     jsonb,                             -- {"indicator":"...","geo":"79","period":"2025","value":..}
  section_key    text,                              -- phần nào của báo cáo
  importance     smallint NOT NULL DEFAULT 2 CHECK (importance BETWEEN 1 AND 3),
  final_support  research.support_level NOT NULL DEFAULT 'not_checked',
  included_in_report boolean NOT NULL DEFAULT true,
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE research.claim_evidence (
  claim_id       uuid NOT NULL REFERENCES research.claims ON DELETE CASCADE,
  evidence_id    uuid NOT NULL REFERENCES evidence.evidence_items,
  role           text NOT NULL DEFAULT 'support' CHECK (role IN ('support','counter','context')),
  support        research.support_level NOT NULL DEFAULT 'not_checked',
  checked_by     text,                              -- verifier model hoặc user
  checked_at     timestamptz,
  rationale      text,
  PRIMARY KEY (claim_id, evidence_id)
);

CREATE TABLE research.verification_results (
  verification_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id         uuid NOT NULL REFERENCES research.research_runs ON DELETE CASCADE,
  round_no       smallint NOT NULL,
  claims_total   int NOT NULL,
  claims_supported int NOT NULL,
  claims_partial int NOT NULL,
  claims_unsupported int NOT NULL,
  claims_contradicted int NOT NULL,
  citation_accuracy numeric(5,4),
  faithfulness   numeric(5,4),
  passed         boolean NOT NULL,
  detail         jsonb,
  created_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (run_id, round_no)
);

CREATE TABLE research.approvals (
  approval_id    uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id         uuid NOT NULL REFERENCES research.research_runs ON DELETE CASCADE,
  subject        text NOT NULL CHECK (subject IN ('plan','report','budget_increase','source_exception')),
  subject_id     uuid,                              -- plan_id hoặc report_version_id
  decision       text NOT NULL CHECK (decision IN ('approved','rejected','changes_requested')),
  decided_by     uuid NOT NULL REFERENCES core.app_users,
  comment        text,
  decided_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE research.report_versions (
  report_version_id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  run_id         uuid NOT NULL REFERENCES research.research_runs ON DELETE CASCADE,
  version_no     int NOT NULL,
  markdown_object_key text NOT NULL,                -- reports/{tenant}/{run}/{v}/report.md
  archive_object_key  text,                         -- zip: report.md + evidence.jsonl + snapshots
  status         text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','approved','published','withdrawn')),
  created_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (run_id, version_no)
);

CREATE TABLE research.research_run_data_pins (    -- để tái lập báo cáo
  run_id         uuid NOT NULL REFERENCES research.research_runs ON DELETE CASCADE,
  dataset_id     uuid NOT NULL REFERENCES catalog.source_datasets,
  release_id     uuid REFERENCES obs.dataset_releases,
  as_of          timestamptz NOT NULL,
  qdrant_snapshot text,
  PRIMARY KEY (run_id, dataset_id)
);

CREATE TABLE research.memory_items (              -- long-term memory ngoài checkpointer
  memory_id      uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  tenant_id      uuid NOT NULL REFERENCES core.tenants,
  user_id        uuid REFERENCES core.app_users,
  namespace      text NOT NULL,                     -- user_pref, entity_note, prior_finding
  key            text NOT NULL,
  value          jsonb NOT NULL,
  source_run_id  uuid REFERENCES research.research_runs,
  expires_at     timestamptz,
  updated_at     timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, namespace, key)
);

-- ---------------------------------------------------------------------
-- ops: chi phí, audit, an ninh
-- ---------------------------------------------------------------------
CREATE TABLE ops.llm_usage (
  usage_id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id      uuid REFERENCES core.tenants,
  run_id         uuid REFERENCES research.research_runs,
  task_id        uuid REFERENCES research.research_tasks,
  purpose        text NOT NULL,                     -- agent, embedding, rerank, extraction, eval
  provider       text NOT NULL,
  model          text NOT NULL,
  input_tokens   int NOT NULL DEFAULT 0,
  output_tokens  int NOT NULL DEFAULT 0,
  cached_tokens  int NOT NULL DEFAULT 0,
  cost_usd       numeric(12,6) NOT NULL DEFAULT 0,
  price_version  text,
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ON ops.llm_usage (tenant_id, created_at);
CREATE INDEX ON ops.llm_usage (run_id);

CREATE TABLE ops.api_usage (
  usage_id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id      uuid REFERENCES core.tenants,
  run_id         uuid REFERENCES research.research_runs,
  ingestion_run_id uuid REFERENCES ingest.ingestion_runs,
  provider       text NOT NULL,                     -- uncomtrade, web_search, worldbank
  units          int NOT NULL DEFAULT 1,
  cost_usd       numeric(12,6) NOT NULL DEFAULT 0,
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ops.audit_events (
  audit_id       bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id      uuid REFERENCES core.tenants,
  actor          text NOT NULL,                     -- user:<id>, system, agent:<role>
  action         text NOT NULL,                     -- license_change, export_report, delete_tenant_data ...
  object_type    text,
  object_id      text,
  detail         jsonb,
  created_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ops.security_events (
  security_event_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  tenant_id      uuid REFERENCES core.tenants,
  run_id         uuid REFERENCES research.research_runs,
  event_type     text NOT NULL,                     -- prompt_injection_detected, allowlist_block, pii_detected, budget_pause
  severity       text NOT NULL CHECK (severity IN ('info','low','medium','high')),
  raw_asset_id   uuid REFERENCES ingest.raw_assets,
  detail         jsonb,
  created_at     timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------
-- View tiện dụng cho retrieval gateway
-- ---------------------------------------------------------------------
-- Chỉ trả dữ liệu đã duyệt license.
CREATE VIEW obs.v_latest_observations AS
SELECT o.observation_id, i.indicator_code, i.name_vi AS indicator_name,
       g.code AS geo_code, g.name_vi AS geo_name, o.dimensions,
       o.period_start, o.period_end, o.frequency, o.value, o.unit_code,
       o.is_estimate, r.release_date, r.is_preliminary, d.dataset_code,
       o.raw_asset_id, o.derived_from
FROM obs.indicator_observations o
JOIN ref.indicators i       ON i.indicator_id = o.indicator_id
JOIN ref.geographies g      ON g.geo_id = o.geo_id
JOIN obs.dataset_releases r ON r.release_id = o.release_id
JOIN catalog.source_datasets d ON d.dataset_id = r.dataset_id
WHERE o.is_latest AND d.license_status = 'APPROVED';

-- Tỷ lệ claim có bằng chứng supported/partial cho từng run (chỉ số W1 >= 90%).
CREATE VIEW research.v_run_citation_quality AS
SELECT c.run_id,
       count(*) FILTER (WHERE c.claim_type IN ('FACT','ESTIMATE')) AS factual_claims,
       count(*) FILTER (WHERE c.claim_type IN ('FACT','ESTIMATE')
                          AND EXISTS (SELECT 1 FROM research.claim_evidence ce WHERE ce.claim_id = c.claim_id)) AS with_evidence,
       count(*) FILTER (WHERE c.final_support = 'supported') AS supported,
       count(*) FILTER (WHERE c.final_support = 'contradicted') AS contradicted
FROM research.claims c
WHERE c.included_in_report
GROUP BY c.run_id;

-- ---------------------------------------------------------------------
-- Row Level Security: dữ liệu dùng chung (tenant_id NULL) + dữ liệu của tenant hiện tại
-- Ứng dụng đặt: SET app.tenant_id = '<uuid>' cho mỗi connection/transaction.
-- ---------------------------------------------------------------------
CREATE FUNCTION core.current_tenant() RETURNS uuid LANGUAGE sql STABLE AS
$$ SELECT nullif(current_setting('app.tenant_id', true), '')::uuid $$;

ALTER TABLE doc.documents ENABLE ROW LEVEL SECURITY;
CREATE POLICY documents_tenant ON doc.documents
  USING (tenant_id IS NULL OR tenant_id = core.current_tenant());

ALTER TABLE ingest.raw_assets ENABLE ROW LEVEL SECURITY;
CREATE POLICY raw_assets_tenant ON ingest.raw_assets
  USING (tenant_id IS NULL OR tenant_id = core.current_tenant());

ALTER TABLE evidence.evidence_items ENABLE ROW LEVEL SECURITY;
CREATE POLICY evidence_tenant ON evidence.evidence_items
  USING (tenant_id IS NULL OR tenant_id = core.current_tenant());

ALTER TABLE research.research_runs ENABLE ROW LEVEL SECURITY;
CREATE POLICY runs_tenant ON research.research_runs
  USING (tenant_id = core.current_tenant());

ALTER TABLE research.memory_items ENABLE ROW LEVEL SECURITY;
CREATE POLICY memory_tenant ON research.memory_items
  USING (tenant_id = core.current_tenant());

-- Ghi chú: role ứng dụng không phải owner của bảng để RLS có hiệu lực;
-- job ingest dùng role riêng có BYPASSRLS. Bảng con (claims, tasks...) đi qua run_id,
-- nên API chỉ truy cập qua run đã lọc; bật RLS cho bảng con ở tuần 3 nếu cần.
