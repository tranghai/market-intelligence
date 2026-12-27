# Architecture

## Data layers

Eight layers, with a control plane beside them.

| Layer | What it holds | Store |
| --- | --- | --- |
| 1. Sources | NSO, World Bank, UN Comtrade, customs, PCI, company websites (excerpt only), third-party reports (cite only), APIs, files | |
| 2. Ingestion | Connectors, scheduler, change detection; every fetch checks `catalog.can_fetch` and records a job run | PostgreSQL (`ops`) |
| 3. Bronze | Unchanged raw files: `raw/{source}/{dataset}/{yyyy}/{mm}/{dd}/{run_id}/` | S3-compatible storage |
| 4. Processing and quality | Parsing, OCR, validation, normalisation, dedupe, entity resolution, vintages, province and VSIC crosswalks; failed rows go to quarantine | |
| Silver structured | Canonical entities, indicators, observations with release and unit | PostgreSQL |
| Silver documents | Documents, versions, chunks; chunk and embed (BGE-M3), synced to Qdrant through an outbox table | Object storage, PostgreSQL, Qdrant |
| 5. Gold | Catalog, metrics, entity relationships, aggregates, features | PostgreSQL; Parquet and DuckDB for bulk analysis |
| 6A, 6B | SQL and time series; hybrid dense and sparse search with rerank | PostgreSQL; Qdrant |
| 7. Research gateway | MCP server: query_metric, search_documents, get_evidence, list_datasets; tenant and rights checks, tool budget, tracing | |
| 8. Consumers | Research agents, research chat, report generator; write back runs, claims, costs and traces | PostgreSQL, object storage |

Control plane (across all layers): source registry and dataset rights, job runs,
lineage, data quality and freshness, Evidence Registry, tracing (LangSmith, later
LangFuse), golden set evaluation, roles and row-level security.

## Tool choices

- PostgreSQL 16: the core store, with row-level security by tenant.
- S3-compatible storage: raw and processed files; code against the S3 API so the
  server can change.
- Qdrant: hybrid retrieval with tenant and rights payload filters.
- DuckDB: a tool for bulk CSV and Parquet work, not an app store.
- Parquet: file format for bulk parsed data and frozen eval snapshots.
- GraphRAG: not in weeks 1 to 3; entity relationships live in PostgreSQL. A bounded
  trial in week 4 is kept only if it beats hybrid retrieval on the golden set.

## Data coverage after migration 0005

| Need | Where |
|---|---|
| Compare VND and USD figures | `ref.fx_rates`, `ref.fx_convert()` (returns NULL when no rate covers the date) |
| One meaning and formula per metric | `ref.metric_definitions` (versioned, one approved version per code) |
| Market size and share estimates | value in `obs.indicator_observations` with `is_estimate`; inputs in `obs.derivation_inputs`; method, range and assumptions in `obs.estimate_methods` |
| Competitor agent, entity graph | `entity.company_relationships` (agents may only propose), `entity.competitor_sets` |
| Customer agent | `obs.review_aggregates`; short scrubbed quotes in `doc.review_excerpts` |
| Personal data record (Law 91/2025, Decree 356/2025) | `catalog.personal_data_register`, gaps in `catalog.v_personal_data_gaps` |
| Golden set and RAGAS scores | schema `eval`: `golden_questions`, `eval_runs`, `eval_results`, `v_eval_summary` |
| Provinces 2008 to 2025 and from 2025, crosswalk | `db/reference/*.csv` loaded by `db/seeds/load_reference_csv.sql` |

Still open: sources for weeks 2 to 4 in the registry, HS and VSIC 2025 full lists, connectors and parsers, backup and restore, retention periods (proposal only).

## Main tables

```mermaid
erDiagram
  data_sources ||--o{ source_datasets : publishes
  source_datasets ||--o{ ingestion_jobs : scheduled_as
  ingestion_jobs ||--o{ ingestion_runs : runs
  source_datasets ||--o{ raw_assets : lands
  ingestion_runs ||--o{ raw_assets : first_fetched
  source_datasets ||--o{ dataset_releases : releases
  dataset_releases ||--o{ indicator_observations : contains
  indicators ||--o{ indicator_observations : measures
  geographies ||--o{ indicator_observations : located
  raw_assets ||--o{ indicator_observations : provenance
  raw_assets ||--o{ document_versions : parsed_into
  documents ||--o{ document_versions : has
  document_versions ||--o{ document_chunks : split_into
  companies ||--o{ company_financials : reports
  companies ||--o{ company_events : has
  raw_assets ||--o{ evidence_items : backs
  evidence_items }o--o{ claims : claim_evidence
  research_runs ||--o{ research_plans : plans
  research_runs ||--o{ research_tasks : executes
  research_tasks ||--o{ agent_steps : steps
  agent_steps ||--o{ tool_calls : calls
  research_runs ||--o{ claims : asserts
  research_runs ||--o{ report_versions : produces
  research_runs ||--o{ research_run_data_pins : pins
  research_runs ||--o{ llm_usage : costs
```

## Code layers

One package, `mi`, in four layers. A layer uses only the ones below it in this table; `lint-imports` checks that
in CI.

| Layer | Holds | May use |
| --- | --- | --- |
| `mi.entrypoints` | the commands (`python -m mi ...`), the MCP server, `settings.py` (the only reader of `.env`), `bootstrap.py` (the only place that opens connections and picks adapters) | everything below |
| `mi.infrastructure` | one package per technology: `postgres` (all SQL), `qdrant`, `storage` (MinIO, folders), `http`, `embedding`, `parsing`, `sources` (one module per data source), `llm` | application, domain |
| `mi.application` | the use cases, and in `ports` the protocols they need from outside | domain |
| `mi.domain` | business rules and data types: observations, documents, chunking, legal texts, what a licence allows, where Customs tables are; standard library only, no I/O | nothing |

The use cases:

| Module in `mi.application` | What it does | Ports it needs |
| --- | --- | --- |
| `ingestion.run_dataset` | one dataset end to end: fetch, keep the original, parse, load, check, commit or undo | `IngestUnitOfWork`, `ObjectStore`, `SourceConnector`, `HttpClient` |
| `ingestion.quality_checks` | the rules of `catalog.dq_rules`, one function each | `QualityFigures` |
| `ingestion.sync_customs_tables` | which Customs tables are missing, download, load, drop what the official table no longer has | `TableFolder`, `HttpClient` |
| `documents.load_documents` | versions, chunks, evidence and index jobs | `DocumentStore` |
| `documents.index_documents` | carry out the index jobs | `IndexQueue`, `VectorIndex`, `Embedder` |
| `documents.legal_register` | the register of legal texts | `LegalRegister` |
| `retrieval.tools` | the four tools agents read with | `MetricReader`, `PassageReader`, `EvidenceReader`, `VectorIndex`, `Embedder` |
| `evaluation.golden_check` | expected answers against what an agent can read | the four tools |

What stays in the database, on purpose: tenant isolation (row-level security), whether a dataset may be used
(`catalog.can_fetch`), the text limits of a licence, and whether a legal text is in force on a day
(`doc.legal_status`). Every program that connects gets the same answer.

Not built yet: OCR (scanned PDFs are reported as `no_text`), a reranker, web search in the gateway, a scheduler,
the research agents, and answer quality scores (RAGAS).

### Where new code goes

- **A data source:** a class in `infrastructure/sources` with `fetch`, `parse` and `get_next_cursor`, its name in
  `CONNECTORS` there, and the dataset in `registry/` and a migration.
- **A data quality rule:** a function in `application/ingestion/quality_checks.py`, listed in `CHECKS`, and a row in
  `catalog.dq_rules`. If it needs a new count, add it to `QualityFigures` and `infrastructure/postgres/quality.py`.
- **A gateway tool:** a use case in `application/retrieval`, a method on `RetrievalTools`, and its description for the
  model in `entrypoints/mcp_server/server.py`.
- **A command:** a module in `entrypoints/cli`, listed in `COMMANDS`.
- **The agents:** `application/research` for the steps, `infrastructure` for the graph and the MCP client. They reach
  data only through the gateway, so they import neither `application.retrieval` nor `application.ingestion`.

## Rules

- Data flows one way: connectors, ingestion, processing, intelligence and documents,
  retrieval, gateway, agents. Agents read data only through the gateway.
- Migrations are forward only; a merged migration file is never edited.
- SQL is only in `infrastructure/postgres` and `db/`; environment variables are read only in `entrypoints/settings.py`.
- Loading and checking share one transaction: a failed check leaves nothing behind.
