# market-intelligence

Market Intelligence & Deep Research platform: a multi-agent research system for four
Vietnamese industries (export, maritime, e-commerce, F&B), built on a governed data
foundation.

This branch holds the data foundation: the PostgreSQL 16 schema and migrations, the
week 1 export source registry, roles for tenant security, and a local stack with
Qdrant and S3-compatible object storage in Docker. See [docs/architecture.md](docs/architecture.md)
for the layers and [docs/RUN.md](docs/RUN.md) to run it.

## Quick start

PostgreSQL runs on your own machine (16 or 17); Docker runs only Qdrant and MinIO.
MinIO AIStor needs your own free license file at `infra/minio.license`
(https://min.io/pricing), and the four buckets are created once by hand.

```powershell
Copy-Item .env.example .env    # then set the values in .env
$env:Path = "C:\Program Files\PostgreSQL\17\bin;$env:Path"   # your version folder
$env:PGHOST = "localhost"; $env:PGUSER = "postgres"; $env:PGPASSWORD = Read-Host "postgres password"
powershell -ExecutionPolicy Bypass -File .\db\build_db.ps1   # database "mi", ends with 14 PASS
docker compose up -d                                           # Qdrant and MinIO
```

Every step, with checks and fixes: [docs/RUN.md](docs/RUN.md).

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
