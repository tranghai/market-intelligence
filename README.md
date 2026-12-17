# market-intelligence

Market Intelligence & Deep Research platform: a multi-agent research system for four
Vietnamese industries (export, maritime, e-commerce, F&B), built on a governed data
foundation.

This branch holds the data foundation: the PostgreSQL 16 schema and migrations, the
week 1 export source registry, roles for tenant security, and a local stack with
Qdrant and S3-compatible object storage. See [docs/architecture.md](docs/architecture.md)
for the layers and [docs/RUN.md](docs/RUN.md) to run it.

## Quick start

Everything in Docker (PostgreSQL, Qdrant, MinIO). MinIO AIStor needs your own free
license file at `infra/minio.license` (https://min.io/pricing), and the four buckets
are created once by hand (see docs/RUN.md):

```powershell
Copy-Item .env.example .env    # then set the passwords in .env
docker compose up -d
docker compose ps -a           # db-init and qdrant-init should show exited (0)
```

PostgreSQL 16 installed on Windows, SQL files only:

```powershell
powershell -ExecutionPolicy Bypass -File .\db\build_db.ps1
```

Both paths, step by step, with checks and fixes: [docs/RUN.md](docs/RUN.md).

## Layout

```
db/            migrations (forward only), seeds, roles, checks, build scripts
infra/         init scripts, Qdrant collection, tools image
registry/      reviewed source and dataset registry (YAML)
scripts/       registry vs catalog check
src/mi/        Python package: connectors, later ingestion, processing, retrieval,
               gateway (MCP server), agents, eval
docs/          architecture, how to run, design notes
```

Status: draft for review. All week 1 datasets are pending a terms review, so no
connector may fetch until each is approved with `catalog.approve_dataset`.
