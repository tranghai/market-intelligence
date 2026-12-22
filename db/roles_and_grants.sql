-- =====================================================================
-- Roles and grants. Draft by Claude, 2026-12-17, for the project owner to review.
-- Run last, as the user that owns the tables (the one that ran schema.sql).
--
-- Row-level security only works for roles that do not own the tables, so
-- the app never connects as the owner. Four group roles, no passwords here:
--   mi_app       API, Retrieval Gateway, agents' tools. RLS applies.
--   mi_ingest    Connectors, parsers, loaders, indexer. BYPASSRLS, because it
--                writes shared and tenant data; never used by agents.
--   mi_reviewer  People who approve datasets (catalog.approve_dataset).
--   mi_readonly  Analysts and dashboards. RLS applies.
-- Create login users yourself and grant one of these, for example:
--   CREATE ROLE gateway_svc LOGIN PASSWORD '...' IN ROLE mi_app;
-- =====================================================================

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mi_app')      THEN CREATE ROLE mi_app NOLOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mi_ingest')   THEN CREATE ROLE mi_ingest NOLOGIN BYPASSRLS; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mi_reviewer') THEN CREATE ROLE mi_reviewer NOLOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'mi_readonly') THEN CREATE ROLE mi_readonly NOLOGIN; END IF;
END $$;

-- Nobody gets default rights on new functions; grant them one by one.
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA catalog, research FROM PUBLIC;

GRANT USAGE ON SCHEMA core, catalog, ingest, ref, entity, obs, doc, evidence, research, ops, eval
  TO mi_app, mi_ingest, mi_reviewer, mi_readonly;
GRANT EXECUTE ON FUNCTION core.current_tenant() TO mi_app, mi_ingest, mi_reviewer, mi_readonly;

-- Read access: everyone reads reference, catalog and canonical data (RLS filters tenants).
GRANT SELECT ON ALL TABLES IN SCHEMA core, catalog, ref, entity, obs, doc, evidence
  TO mi_app, mi_ingest, mi_reviewer, mi_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA research TO mi_app, mi_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA ingest TO mi_ingest, mi_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA ops TO mi_ingest, mi_readonly;

-- mi_app: owns the research runtime; may store live web results as raw asset + evidence
-- (the Gateway fetch tool), propose entity candidates, and write usage and audit rows.
GRANT INSERT, UPDATE ON ALL TABLES IN SCHEMA research TO mi_app;
GRANT DELETE ON research.memory_items TO mi_app;
GRANT EXECUTE ON FUNCTION research.pinned_observations(uuid) TO mi_app, mi_readonly;
GRANT INSERT ON ingest.raw_assets, ingest.raw_fetch_events TO mi_app;
GRANT SELECT ON ingest.raw_assets TO mi_app;
GRANT INSERT ON evidence.evidence_items, evidence.evidence_relations TO mi_app;
GRANT INSERT ON entity.entity_resolution_candidates TO mi_app;
GRANT INSERT ON ops.llm_usage, ops.api_usage, ops.audit_events, ops.security_events TO mi_app;

-- mi_ingest: the data foundation. No DELETE on evidence; evidence updates are limited
-- to redaction by the trigger from migration 0003.
GRANT INSERT, UPDATE ON ALL TABLES IN SCHEMA catalog, ingest, ref, entity, obs, doc TO mi_ingest;
GRANT DELETE ON doc.document_chunks, doc.legal_register, doc.legal_relations, ingest.run_checkpoints,
  ingest.quarantine_records TO mi_ingest;
GRANT INSERT, UPDATE ON evidence.evidence_items, evidence.evidence_relations,
                         evidence.source_credibility_assessments TO mi_ingest;
GRANT INSERT, UPDATE ON ops.index_outbox, ops.llm_usage, ops.api_usage, ops.audit_events, ops.security_events TO mi_ingest;
GRANT EXECUTE ON FUNCTION catalog.can_fetch(uuid) TO mi_ingest, mi_app;

-- mi_reviewer: approves datasets and edits rights; nothing else.
GRANT INSERT, UPDATE ON catalog.dataset_rights, catalog.license_reviews TO mi_reviewer;
GRANT UPDATE (license_status, owner_user_id, updated_at) ON catalog.source_datasets TO mi_reviewer;
GRANT INSERT ON ops.audit_events TO mi_reviewer;
GRANT EXECUTE ON FUNCTION catalog.approve_dataset(text, uuid, catalog.license_status, text, text, int) TO mi_reviewer;

-- Added with migration 0005 ------------------------------------------------
-- Evaluation: the eval runner logs in as mi_app; reviewers curate the golden set.
GRANT SELECT ON ALL TABLES IN SCHEMA eval TO mi_app, mi_reviewer, mi_readonly;
GRANT INSERT, UPDATE ON eval.eval_runs, eval.eval_results TO mi_app;
GRANT INSERT, UPDATE ON eval.golden_questions TO mi_reviewer, mi_ingest;
-- Agents may only PROPOSE a company relationship; a reviewer approves it.
GRANT INSERT ON entity.company_relationships TO mi_app;
CREATE POLICY company_rel_app_proposes ON entity.company_relationships AS RESTRICTIVE
  FOR INSERT TO mi_app
  WITH CHECK (status = 'proposed' AND basis = 'agent_inferred');
GRANT UPDATE (status, evidence_id) ON entity.company_relationships TO mi_reviewer;
GRANT UPDATE (status, reviewed_by) ON obs.estimate_methods TO mi_reviewer;
GRANT INSERT, UPDATE ON catalog.personal_data_register TO mi_reviewer;
GRANT EXECUTE ON FUNCTION ref.fx_convert(numeric, text, text, date, text, text)
  TO mi_app, mi_ingest, mi_reviewer, mi_readonly;

-- Tables created later by the same owner get the same read rights.
ALTER DEFAULT PRIVILEGES IN SCHEMA catalog, ref, entity, obs, doc, evidence, eval
  GRANT SELECT ON TABLES TO mi_app, mi_ingest, mi_reviewer, mi_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA research GRANT SELECT, INSERT, UPDATE ON TABLES TO mi_app;
