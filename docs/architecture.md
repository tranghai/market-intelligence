# Architecture

Eight layers, with a control plane beside them. Draft, 17 Dec 2026.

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

## Rules

- Data flows one way: connectors, ingestion, processing, intelligence and documents,
  retrieval, gateway, agents. Agents read data only through the gateway.
- Migrations are forward only; a merged migration file is never edited.
