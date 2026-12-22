# Architecture

Eight layers, with a control plane beside them. Draft, updated 23 Dec 2026.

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

## Which package does what

| Layer | Code | State |
| --- | --- | --- |
| 2. Ingestion | `mi.connectors`, `mi.ingest` | built for the week 1 export sources; runs by hand, no scheduler |
| 4. Processing | `mi.connectors` (parsing), `mi.ingest.dq`, `mi.docs` (extract, chunk, embed, index) | built; no OCR, so scanned PDFs are reported as `no_text` |
| 6A, 6B. Retrieval | `mi.gateway.tools`, `mi.docs.search` | built; hybrid search without a reranker |
| 7. Gateway | `mi.gateway` | built: 4 tools; web search not added yet |
| 8. Agents | none yet | next step |
| Evaluation | `mi.eval`, `evals/golden/` | numbers and retrieval checked; answer quality (RAGAS) not built |

Imports go one way: `connectors` and `docs` do not import `ingest` or `gateway`; `gateway` may import
`docs`; agents call the gateway through MCP and import neither `ingest` nor `docs`.

## Rules

- Data flows one way: connectors, ingestion, processing, intelligence and documents,
  retrieval, gateway, agents. Agents read data only through the gateway.
- Migrations are forward only; a merged migration file is never edited.
