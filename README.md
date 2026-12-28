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

## Everyday use

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\windows\load_customs.ps1   # new Customs tables each month, then the golden set
powershell -ExecutionPolicy Bypass -File .\scripts\windows\refresh_data.ps1   # everything: load, coverage, golden sets
python -m mi                                                                   # the single commands
```

| Command | What it does |
| --- | --- |
| `python -m mi ingest --dataset <code>` | fetch and load a dataset |
| `python -m mi customs-tables` | download and load the monthly Customs tables |
| `python -m mi legal-register` | load the register of legal texts, show which are in force |
| `python -m mi index` | embed new document chunks and put them in Qdrant |
| `python -m mi search "..."` | search the documents the way an agent does |
| `python -m mi golden-check` | check the golden sets against the database |
| `python -m mi gateway`, `gateway-smoke` | run the Retrieval Gateway, or try it once |

## Layout

```
src/mi/            the Python package (docs/architecture.md); each block has the layers domain, application, infrastructure
  data_pipeline/     prepares the data: fetch, parse, check, load, index
  retrieval/         reads it: the tools of the gateway, golden check
  research/          answers questions through the gateway's tools, every number checked
  shared/            what both need: document and legal rules, embedding, vector index, chat models
  entrypoints/       commands, MCP server, settings, wiring
tests/             one folder per block; tests/integration needs a built database
evals/golden/      golden questions (YAML): export_w1, import_w1, fta_w1, pilot_draft (weeks 2 to 4)
registry/          reviewed sources, Customs table addresses, FTA texts and legal register
db/                migrations (forward only), seeds, reference data, roles, checks, build scripts
infra/             logins, Qdrant collection, tools image
scripts/           helpers for people; scripts/windows/ holds the PowerShell entry points
docs/              architecture, how to run
data/, logs/       local only, ignored by git
```

## Checks before a pull request

```powershell
python -m pip install -e .[dev]
python scripts/check.py      # style, security, layers, dead code, tests
```

Set `PGDATABASE` to a scratch database to include the integration tests. `CLAUDE.md` and `.claude/skills/` hold the
rules that Claude follows when it writes code here; they are worth reading for people too.

CI runs the same on a database built from nothing. Never point the integration tests at your real database: they
write made-up numbers.
