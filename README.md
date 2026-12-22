# market-intelligence

Market Intelligence & Deep Research platform: a multi-agent research system for four
Vietnamese industries (export, maritime, e-commerce, F&B), built on a governed data
foundation.

Working today: the PostgreSQL schema and migrations, the week 1 export sources with their
connectors, document search over the FTA circulars (BGE-M3 and Qdrant), and the Retrieval
Gateway (MCP) that agents read through. The research agents come next. See
[docs/architecture.md](docs/architecture.md) for the layers and [docs/RUN.md](docs/RUN.md) to run it.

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

## Everyday use (Windows)

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\windows\refresh_data.ps1   # load, check coverage, golden set
python -m unittest discover -s tests                                         # tests
```

## Layout

```
src/mi/            the Python package
  connectors/        one module per source; turns raw files into points or documents
  ingest/            fetch, store, load, data quality checks, run log
  docs/              text extraction, chunking, embedding, index, search, legal register
  gateway/           MCP server: the only way agents read data
  eval/              golden set checks
  llm/               model and provider settings per role
evals/golden/      golden questions (YAML): export_w1, fta_w1, pilot_draft (weeks 2 to 4)
registry/          reviewed sources, FTA texts and legal register (YAML)
db/                migrations (forward only), seeds, reference data, roles, checks, build scripts
infra/             logins, Qdrant collection, tools image
scripts/           command line helpers; scripts/windows/ holds the PowerShell entry points
tests/             unit and database tests
docs/              architecture, how to run, design notes
data/, logs/       local only, ignored by git
```

Where new files go: code in `src/mi`, a repeatable command in `scripts`, a schema change in a new
`db/migrations` file. One-time fix scripts and patches stay out of the repo root and are deleted
once run. `run_fix_citations.ps1` in the root is one of these, waiting for its run.
