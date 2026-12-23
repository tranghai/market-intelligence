# Run the data foundation locally

Draft by Claude, 2026-12-17. Written for Windows (PowerShell); the commands are the same
on Linux and macOS, except where noted.

The setup has two parts:

| Part | Runs on | Built by |
|---|---|---|
| PostgreSQL database `mi` | the PostgreSQL installed on your machine (16 or 17) | `db\build_db.ps1`, or the 10 SQL files run by hand |
| Qdrant and MinIO | Docker | `docker compose up -d` |

PostgreSQL is not in `docker-compose.yml`, so Docker never starts a second PostgreSQL
or competes for port 5432. The database is built from 10 files in a fixed order, then 14
checks that must all say PASS. The checks run in CI on PostgreSQL 16.15; PostgreSQL 17
is expected to work but has not been tested yet.

## Before you start

1. Clone the repo. The file `.gitattributes` keeps Linux line endings in the `.sh`, `.sql`
   and `.csv` files. If you cloned before this file was added, the simplest fix is a fresh
   clone. Or, inside the repo, with no uncommitted changes you want to keep (the reset
   throws them away; `.env` is not touched):

   ```powershell
   git pull
   git rm -r --cached -q .
   git reset --hard
   ```

2. Create `.env` from the template and set the values:

   ```powershell
   Copy-Item .env.example .env
   notepad .env
   ```

   | Setting | What to put |
   |---|---|
   | `MI_DB` | name of the database, `mi` unless you want another |
   | `MI_APP_PASSWORD` and the other three `MI_*_PASSWORD` | fill the ones you want a login for; an empty one is skipped |
   | `PG_PORT`, `PG_USER`, `PG_PASSWORD` | your PostgreSQL, used only by the optional registry check in Docker |
   | `QDRANT_HTTP_PORT`, `QDRANT_GRPC_PORT` | `6333` and `6334`, or other free ports (for example `6343`, `6344`) if another Qdrant already uses them; then set `MI_QDRANT_URL` to the same HTTP port (for example `http://localhost:6343`), or the scripts reach the other Qdrant |
   | `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD` | object storage admin; the password needs at least 8 characters |
   | `MINIO_IMAGE` | leave as is (MinIO AIStor); it needs the free license file at `infra/minio.license` (request it at https://min.io/pricing) |
   | passwords with `$` | wrap the value in single quotes, for example `'abc$def'`, or Compose drops the `$` part |

   `.env` is in `.gitignore`. Never commit it.

3. Put `psql` on PATH for this PowerShell window. Find your version folder first:

   ```powershell
   Get-ChildItem "C:\Program Files\PostgreSQL"          # shows 16, 17, ...
   $env:Path = "C:\Program Files\PostgreSQL\17\bin;$env:Path"   # use the number you saw
   psql --version
   ```

   This lasts for this window only. To keep it, add the same `bin` folder to Path under
   System Properties > Environment Variables, then open a new PowerShell.

4. Set the connection for this window:

   ```powershell
   $env:PGHOST = "localhost"
   $env:PGPORT = "5432"
   $env:PGUSER = "postgres"
   $env:PGPASSWORD = Read-Host "postgres password"   # or use %APPDATA%\postgresql\pgpass.conf
   ```

---

## Step 1: build the database

### Option A: the build script (recommended)

```powershell
powershell -ExecutionPolicy Bypass -File .\db\build_db.ps1            # builds database "mi"
```

`build_db.ps1` creates the database in UTF-8, runs the 10 files in order, stops at the
first error, runs the 14 checks, then creates the logins from the `MI_*_PASSWORD` values
in `.env`. Use `-Db mi_dev` for another name and `-SkipLogins` to skip the logins. If the
database already exists it skips the build, so drop it first to rebuild: `dropdb mi`.

On Linux or macOS: export the `PG*` settings and any `MI_*_PASSWORD` values, then
`MI_DB=mi bash infra/db_init.sh` (or `make db`) does the build, the checks and the logins.

### Option B: one file at a time with psql

Run these from the `db` folder, because `seeds/load_reference_csv.sql` reads the CSV files
by a relative path:

```powershell
cd db
$env:PGCLIENTENCODING = "UTF8"        # the files hold Vietnamese text
createdb --encoding=UTF8 --template=template0 mi
```

Then run each file, in this order, with
`psql -X -v ON_ERROR_STOP=1 -d mi -f <file>`:

| # | File | What it does |
|---|---|---|
| 1 | `migrations/0001_schema.sql` | 10 schemas, the core tables, views and functions |
| 2 | `seeds/seed_reference.sql` | units, classification systems, Viet Nam, Ha Noi, HCMC, licences |
| 3 | `migrations/0002_multi_sector.sql` | 4 industries, facilities, one grain per source |
| 4 | `seeds/seed_sectors.sql` | sectors, units and 12 indicators |
| 5 | `migrations/0003_collection_governance.sql` | rights, retention, row-level security, outbox, data pins, lineage |
| 6 | `migrations/0004_registry_checks.sql` | registry gaps, `can_fetch`, `approve_dataset` |
| 7 | `seeds/seed_w1_export_catalog.sql` | the 7 week 1 export datasets, all pending review |
| 8 | `migrations/0005_coverage_gaps.sql` | FX, metric definitions, estimates, company relationships, reviews, personal data register, eval |
| 9 | `migrations/0006_w1_registry_fixes.sql` | week 1 release lags, 10 mirror partners, `TRADE_NEWS`, legal set narrowed to FTAs |
| 10 | `migrations/0007_comtrade_vn_partners.sql` | Comtrade with Viet Nam as reporter asks only for the 19 tracked markets and World |
| 11 | `migrations/0008_nso_monthly_report.sql` | the NSO monthly report is found through its listing page |
| 12 | `migrations/0009_customs_pdf_tables.sql` | Customs PDF tables: 59 commodity groups, 85 countries, the connector settings |
| 13 | `migrations/0010_documents.sql` | FTA texts saved by hand: access policy and connector |
| 14 | `seeds/load_reference_csv.sql` | 34 + 63 provinces, the crosswalk, and the pilot HS codes from `reference/*.csv` |
| 15 | `roles_and_grants.sql` | the four group roles and their rights; must run last |

The order matters: each file uses tables from the ones before it, and the grants must
come after every table exists. Every file must finish with no `ERROR`; if one fails, drop
the database and start again from file 1 rather than carrying on.

Check the result:

```powershell
psql -X -v ON_ERROR_STOP=1 -d mi -f checks/check_db.sql
```

All 14 rows must say PASS. The checks run in a transaction that rolls back, so they leave
no data behind.

Logins (optional): `..\infra\dev_logins.sql` takes the passwords as psql variables:

```powershell
psql -X -v ON_ERROR_STOP=1 -d mi -v app_pw=<pw> -v ingest_pw=<pw> -v reviewer_pw= -v readonly_pw= -f ..\infra\dev_logins.sql
```

An empty value skips that login.

---

## Step 2: start Qdrant and MinIO

From the repo root:

```powershell
docker compose up -d
```

That starts `qdrant` (v1.12.6) and `minio`, with every port bound to 127.0.0.1, then runs
one setup job, `qdrant-init` (`infra/qdrant_init.py`), which creates the collection
`mi_chunks_v1`, the alias `mi_chunks` and the payload indexes, then exits. The first run
builds a small Python image, so it takes a few minutes.

### Check that it worked

```powershell
docker compose ps -a              # qdrant and minio running, qdrant-init exited (0)
docker compose logs qdrant-init   # "alias mi_chunks -> mi_chunks_v1"
```

| Service | Address from Windows |
|---|---|
| PostgreSQL (your own) | `localhost:5432`, database `mi` |
| Qdrant | http://localhost:6333/dashboard (or your `QDRANT_HTTP_PORT`) |
| MinIO console | http://localhost:9001 (sign in with `MINIO_ROOT_USER`) |
| MinIO S3 API | http://localhost:9000 |

### Create the buckets (once, by hand)

Nothing creates the object-storage buckets for you. Do this once, and again only after
`docker compose down -v` (which deletes the MinIO data volume):

1. Open the MinIO console at http://localhost:9001 and sign in with `MINIO_ROOT_USER`
   and `MINIO_ROOT_PASSWORD` from `.env`.
2. Create four buckets: `mi-raw`, `mi-parsed`, `mi-archive` and `mi-tenant`
   (if you changed `MI_BUCKET_PREFIX`, use that prefix instead of `mi`).
3. Turn on **Versioning** for `mi-raw`, `mi-archive` and `mi-tenant`, either when you
   create each one or in its settings afterwards. Versioning keeps the original file
   when the same object is written again, which the evidence trail relies on.
   `mi-parsed` does not need it, because parser output is rebuilt by parser version.
4. Leave every bucket private: set no access policy and no anonymous access.

Until `mi-raw` exists, the first fetch fails with a "bucket does not exist" error.

### Pin the MinIO image

`.env.example` uses `quay.io/minio/aistor/minio:latest`, which can change with each
release. After your first `docker compose up -d`, look up the digest you pulled:

```powershell
docker images --digests quay.io/minio/aistor/minio
```

Then set `MINIO_IMAGE=quay.io/minio/aistor/minio@sha256:<digest>` in `.env`, so a new
release only arrives when you change that line.

---

## Later

| To | Run |
|---|---|
| run the 14 checks again | `psql -X -v ON_ERROR_STOP=1 -d mi -f db\checks\check_db.sql` |
| rebuild the database from nothing | `dropdb mi`, then Step 1 again |
| stop Qdrant and MinIO, keep the data | `docker compose down` |
| start them again | `docker compose up -d` (the setup job runs again and skips what exists) |
| delete the Qdrant and MinIO data | `docker compose down -v` (the database is not touched) |
| compare the registry with the catalog | `docker compose run --rm --build tools python scripts/registry_diff.py registry/w1_export.yaml` |
| apply a new migration to an existing database | rebuild from nothing for now; there is no migration runner yet |

The registry check runs in Docker and reaches your PostgreSQL at `host.docker.internal`
with `PG_PORT`, `PG_USER` and `PG_PASSWORD` from `.env`. If it can't connect, run it with
Python on Windows instead, in the window where you set the `PG*` values:
`pip install -r infra\requirements-tools.txt`, then
`python scripts\registry_diff.py registry\w1_export.yaml` (set `$env:PGDATABASE = "mi"` first).

On Linux and macOS, `make db`, `make up`, `make check`, `make registry-diff` and
`make destroy` do the same.

## If something fails

| You see | Cause and fix |
|---|---|
| `psql not found. Add the PostgreSQL bin folder to PATH` | do step 3 of "Before you start", with your version folder (16, 17, ...) |
| `Could not connect to PostgreSQL` | check `PGHOST`, `PGPORT`, `PGUSER` and the password from step 4, and that the PostgreSQL service is running (`Get-Service postgresql*`) |
| a check says FAIL | send the whole output of the build; the database is left as built so you can look |
| `ports are not available` or `driver failed programming external connectivity` for Qdrant | another container already uses 6333 or 6334 (`docker ps --filter publish=6333`): set `QDRANT_HTTP_PORT` and `QDRANT_GRPC_PORT` in `.env` to free ports, then `docker compose up -d` |
| MinIO exits at start with a license error | put your AIStor free-tier license (https://min.io/pricing) at `infra/minio.license`, then `docker compose up -d` |
| MinIO does not start, and `infra\minio.license` is a folder | the license file was missing at the first `up`, so Docker created a folder there: `docker compose down`, delete the folder, put the license file there, then `docker compose up -d` |
| a fetch fails with "bucket does not exist" | create the buckets once (see "Create the buckets") |
| the registry check says `connection refused` or `no pg_hba.conf entry` | run it with Python on Windows instead (see "Later") |

---

## Logins and tenant security

`db/roles_and_grants.sql` creates four group roles without passwords: `mi_app` (API,
gateway, agents), `mi_ingest` (connectors and loaders, bypasses row-level security),
`mi_reviewer` (approves datasets) and `mi_readonly` (analysts). The logins from `.env` are
`mi_app_login` and so on; each switches to its group role when it connects. The app sets
`app.tenant_id` per session so row-level security applies. Never let the app connect as
the table owner, because row-level security does not apply to the owner.

## Update a database you already built (migrations 0006 to 0019)

A database built before 0006 to 0019 needs these files, from the `db` folder. All are safe
to run again and leave your loaded data as it is:

```powershell
cd db
$env:PGCLIENTENCODING = "UTF8"
psql -X -v ON_ERROR_STOP=1 -d mi -f migrations\0006_w1_registry_fixes.sql
psql -X -v ON_ERROR_STOP=1 -d mi -f migrations\0007_comtrade_vn_partners.sql
psql -X -v ON_ERROR_STOP=1 -d mi -f migrations\0008_nso_monthly_report.sql
psql -X -v ON_ERROR_STOP=1 -d mi -f migrations\0009_customs_pdf_tables.sql
psql -X -v ON_ERROR_STOP=1 -d mi -f migrations\0010_documents.sql
psql -X -v ON_ERROR_STOP=1 -d mi -f migrations\0011_wb_macro_indicators.sql
psql -X -v ON_ERROR_STOP=1 -d mi -f migrations\0012_legal_validity.sql
psql -X -v ON_ERROR_STOP=1 -d mi -f migrations\0013_customs_group_hs.sql
psql -X -v ON_ERROR_STOP=1 -d mi -f migrations\0014_evidence_for_numbers.sql
psql -X -v ON_ERROR_STOP=1 -d mi -f migrations\0015_publisher_names.sql
psql -X -v ON_ERROR_STOP=1 -d mi -f migrations\0016_market_names.sql
psql -X -v ON_ERROR_STOP=1 -d mi -f migrations\0017_customs_imports.sql
psql -X -v ON_ERROR_STOP=1 -d mi -f migrations\0018_imports_like_exports.sql
psql -X -v ON_ERROR_STOP=1 -d mi -f migrations\0019_mirror_hkg_can.sql
psql -X -v ON_ERROR_STOP=1 -d mi -f seeds\load_reference_csv.sql
```

0006 prints the five changed datasets with their new lags, 0007 the partner list for
Comtrade with Viet Nam as reporter, 0008 the NSO listing page, 0009 the two Customs
connector rows and the number of commodity groups (59), and the last file adds the
pilot HS codes. 0014 prints how many numbers got an evidence row (0 when run again).

`checks/check_db.sql` is written for a fresh build. On a database where you already ran
the export loader, check 2 stops with an error because the loader registered three more
datasets; that is expected and says nothing is wrong.

`TRADE_NEWS` has no feeds yet. Add a feed only after reading that site's terms: put its
domain in `catalog.access_policies.allow_domains` and its feed URL in the connector config,
then approve the dataset.

## Models for the agents and the judge

Every setting is in `.env`; no code changes. NVIDIA NIM is the default.

| To do this | Change in `.env` |
| --- | --- |
| Use Claude for every role | `MI_LLM_PROVIDER=anthropic` and fill `ANTHROPIC_API_KEY` (then `pip install anthropic`) |
| Use Ollama on this machine for every role | `MI_LLM_PROVIDER=ollama` (no key; first `ollama pull qwen3.5:4b`) |
| Go back to NIM | `MI_LLM_PROVIDER=nim` |
| Local agent, judge still on NIM | `MI_LLM_PROVIDER=ollama` and `MI_JUDGE_PROVIDER=nim` |
| Put only the judge on Claude | `MI_JUDGE_PROVIDER=anthropic` (same for `MI_AGENT_PROVIDER`, `MI_WORKER_PROVIDER`) |
| Use another NIM model | edit `NIM_AGENT_MODEL`, `NIM_WORKER_MODEL` or `NIM_JUDGE_MODEL` |

With Ollama, set the Windows environment variable `OLLAMA_CONTEXT_LENGTH=16384` and restart Ollama:
its OpenAI-style API cannot set the context length per request, and a short one cuts the retrieved
passages without an error. A 4B model is meant for trying things out; keep the judge on NIM so eval
scores stay comparable. A provider that fails is reported; the code never switches to another one by itself.

Then check that each role answers:

```powershell
python scripts\llm_check.py
```

It prints each role's provider and model, then `OK` or `FAIL` with the error for each.
NIM does not offer every catalog model to every key, and it retires models often (HTTP 410
Gone). To see which models answer for your key right now:

```powershell
python scripts\llm_check.py --probe
```

It lists the models your key can see, sends each chat model one short question about 2 s apart,
and prints the ones that answered, fastest first. Put the ones you choose in `NIM_AGENT_MODEL`,
`NIM_WORKER_MODEL` and `NIM_JUDGE_MODEL`, then run `python scripts\llm_check.py` again. Keep the judge model the same between eval
runs, or the scores can't be compared.

## Before the first fetch

All 8 week 1 datasets (7 + `TRADE_NEWS`) are `PENDING_REVIEW`, and `catalog.can_fetch()` is false for each.
For each dataset, read the source's terms, then as the reviewer:

```sql
SELECT catalog.approve_dataset('WB_WDI_TRADE_VN', '<your app_users id>', 'APPROVED',
       '<terms page you read>', 'Read on <date>');
```

## Run the API connectors (World Bank, UN Comtrade)

The runner fetches through the dataset's access policy, keeps each original file once in
the `mi-raw` bucket and in `ingest.raw_assets`, loads `obs.*` with releases and revisions,
runs the DQ rules from `catalog.dq_rules`, and records the run in `ingest.ingestion_runs`.
A dataset that is not approved is refused before any request.

Before the first run: create the `mi_ingest_login` login (Logins, above), and set
`MI_INGEST_DSN`, `COMTRADE_API_KEY` and the MinIO lines in `.env`. Without a Comtrade key
the connector uses the public preview, which stops at 500 rows per call.

```powershell
python -m pip install -e .
python -m mi.ingest.run --dataset WB_WDI_TRADE_VN --dataset UNCOMTRADE_PARTNER_MIRROR --dataset UNCOMTRADE_VN_REPORTED
psql -X -d mi -c "SELECT d.dataset_code, r.state, r.records_fetched, r.records_loaded, r.records_quarantined, r.error_code FROM ingest.ingestion_runs r JOIN ingest.ingestion_jobs j USING (job_id) JOIN catalog.source_datasets d USING (dataset_id) ORDER BY r.started_at DESC LIMIT 5;"
```

Each dataset prints one line: the run state, how many files were fetched and how many rows
were new, revised, unchanged or skipped. A run ends as:

- `SUCCEEDED`: everything loaded and every DQ rule passed.
- `PARTIAL_SUCCESS`: loaded, but some rows had codes that are not in `ref.*` (a country or
  HS code); they are listed in `ingest.quarantine_records`.
- `QUARANTINED`: a DQ rule with severity `fail` failed (`error_code` DQ_FAIL), or every row
  was skipped (NOTHING_LOADED), so nothing from this run was kept; see `ingest.dq_results`
  and `ingest.quarantine_records`.
- `FAILED`: not approved, blocked by the access policy, or an HTTP error; see `error_code`.

Running it again is safe: unchanged files and values add nothing, and a changed value
becomes revision 1 with the old row kept.

## Load Customs tables saved from the website

Customs publishes its statistics as PDF tables. Save the tables from www.customs.gov.vn
(Thống kê) into `data\customs\` (ignored by git), then give each file and the address it
came from; the address is what citations point to, and its date part gives the release date:

```powershell
python -m mi.ingest.run --dataset VN_CUSTOMS_TRADE_MONTHLY --dataset VN_CUSTOMS_TRADE_HALFMONTH `
  --file "data\customs\2025-T12T-5X(VN-CT).pdf" `
  --source-url "https://files.customs.gov.vn/CustomsCMS/TONG_CUC/2026/5/18/2025-T12T-5X(VN-CT).pdf"
```

| Table | Dataset | What is loaded |
| --- | --- | --- |
| 013.K | `VN_CUSTOMS_TRADE_HALFMONTH` | exports per half month and year to date, by commodity group, preliminary |
| 014.K | `VN_CUSTOMS_TRADE_HALFMONTH` | imports per half month and year to date, by commodity group, preliminary |
| 015.T | `VN_CUSTOMS_TRADE_MONTHLY` | exports per month and year to date, by commodity group, preliminary |
| 020.T | `VN_CUSTOMS_TRADE_MONTHLY` | exports per month and year to date, by country and commodity group |
| 016.T | `VN_CUSTOMS_TRADE_MONTHLY` | imports per month and year to date, by commodity group, preliminary |
| 021.T | `VN_CUSTOMS_TRADE_MONTHLY` | imports per month and year to date, by country and commodity group |

Each dataset reads only its own tables, so the same files can go to both. A December
table's year to date is stored as the year (frequency `Y`). The official table ("Chính
thức") replaces the preliminary one ("Sơ bộ") even where the numbers are equal, and a
preliminary table read later never replaces official figures. A commodity group Customs
has not printed before stops the run (`unmapped_group`) until it is added to
`src/mi/connectors/customs.py` and a migration; a country not yet mapped is skipped and
listed in `ingest.quarantine_records`.

### Which HS codes a commodity group covers

Customs groups (`VN_CUSTOMS_GOODS`) are sets of HS codes, set by Cục Hải quan in Quyết định
382/QĐ-CHQ of 13/3/2026 (the correlation table that replaced 3014/QĐ-TCHQ). Migration 0013
stores them for coffee, seafood and the textile groups in `ref.customs_group_hs`, so that a
Customs total can be compared with partner or Comtrade data for the same HS codes:

```sql
SELECT * FROM ref.customs_groups_for_hs('210390');   -- SEAFOOD, partial: only 21039012 is in the group
SELECT * FROM ref.customs_groups_for_hs('520812');   -- TEXTILES and its line FABRICS
```

`full` means the code sits inside the group; `partial` means the code is broader than what
the group takes (HS6 210390 also holds sauces), so figures at that code only approximate the
group.

0013 also makes both Comtrade datasets ask for these codes for coffee, seafood and textiles
(about 85 codes a year, so `COMTRADE_API_KEY` is needed; the public preview stops at 500
rows), and `obs.v_comtrade_by_customs_group` sums Comtrade rows per group with
`codes_found` out of `codes_expected`. 8-digit national lines (seafood 21039012, textiles
58063190) cannot be asked for, so the Comtrade sum leaves them out (`leaves_out_national_lines`).
Run both Comtrade datasets again after applying it.

0018 makes both datasets ask for exports and imports with one code list: the total, every HS
chapter, the codes above and the main import headings (wheat, crude oil, chips, cars and so on),
for 25 partners and World as Viet Nam reports it, and 19 partners as they report it (0019 adds Hong Kong and Canada). A partner's
flow `M` is Viet Nam's export and its flow `X` is Viet Nam's import. In October 2026 Comtrade had
Viet Nam's own report only to 2023, so for 2024 onward the partners' side is the one with figures.

Apply 0013 to an existing database from the `db` folder:
`psql -X -v ON_ERROR_STOP=1 -d mi -f migrations\0013_customs_group_hs.sql`.

## Main files

| Path | Purpose |
| --- | --- |
| `docker-compose.yml`, `.env.example`, `Makefile` | Qdrant and MinIO in Docker, settings and commands |
| `db/build_db.sh`, `db/build_db.ps1` | build the database in order, then run the checks |
| `db/migrations/`, `db/seeds/`, `db/reference/`, `db/roles_and_grants.sql`, `db/checks/check_db.sql` | schema, data, roles and the 14 checks |
| `infra/db_init.sh`, `infra/dev_logins.sql` | Linux and macOS build, then optional logins |
| `infra/qdrant_init.py`, `infra/qdrant_collections.py`, `infra/tools.Dockerfile` | Qdrant collection and the small Python image |
| `registry/w1_export.yaml`, `scripts/registry_diff.py` | reviewed registry of the week 1 datasets and its check |
| `scripts/windows/` | Windows entry points, below |
| `src/mi/connectors/contract.py` | connector protocol, raw object key, retention trim, `can_fetch` helper |

### Windows scripts

Each finds `psql`, reads `.env` and can be run again. Run with
`powershell -ExecutionPolicy Bypass -File .\scripts\windows\<name>`:

| Script | What it does |
| --- | --- |
| `refresh_data.ps1` | runs `load_world_bank`, `setup_gateway`, `load_fta_documents` and `load_comtrade`, loads new Customs tables from `data\customs\new`, checks 2024 to 2026 coverage, runs the golden sets; log in `logs\` |
| `load_world_bank.ps1` | the 7 World Bank indicators |
| `load_comtrade.ps1` | UN Comtrade, Viet Nam's and the partners' reports, exports and imports; prints totals and how much of them the HS chapters add up to |
| `load_customs.ps1` | Customs exports and imports from January 2024: downloads 015.T, 020.T, 016.T and 021.T (slowly, at most 200 requests a day; run again to continue, or each month for the new tables), loads them, prints `db/checks/customs_coverage.sql`. `-Flow M` or `-Flow X` for one side |
| `setup_gateway.ps1` | the `mi_app_login` login and a test of the gateway tools |
| `load_fta_documents.ps1` | loads and embeds the texts in `data\docs\fta`, then the FTA golden set |

`load_customs`, `load_comtrade` and `refresh_data` start Docker Desktop and run `docker compose up -d` themselves
when MinIO or Qdrant is not running, and stop before any download when that fails.

`refresh_data.ps1` does not fetch the NSO monthly report. For that:
`python -m mi.ingest.run --dataset VN_NSO_SOCIOECON_MONTHLY`.

## Documents: FTA texts into doc.* and Qdrant

`python scripts/fetch_fta_texts.py` downloads the circulars listed in `registry/fta_sources.yaml`,
checks each one (number, length, articles) and writes `sources.txt`; scans move to `data\docs\fta_scan`.
Or by hand: save the texts (PDF, .docx, HTML or text; save an old .doc as .docx) into `data\docs\fta\`
and load them, with the address each came from:

```powershell
python -m pip install -e .[embed]          # BGE-M3 through FlagEmbedding; brings torch
python infra\qdrant_init.py                # once: collection mi_chunks_v1 and alias mi_chunks
python -m mi.ingest.run --dataset VN_LEGAL_FTA_TEXTS --file "data\docs\fta\TT-11-2020-TT-BCT.pdf" --source-url "https://..."
python -m mi.docs.index                    # embeds the new chunks and writes them to Qdrant
python -m mi.docs.search "quy tắc xuất xứ hàng dệt may trong EVFTA"
```

The runner splits each text by chapter and article (tables keep their header row on every
chunk), writes `doc.documents`, a version, the chunks and one evidence row per chunk with its
pages, section and character span, and queues the chunks in `ops.index_outbox`. The same file
again adds nothing, unless the chunker changed since (`CHUNKER` in `src/mi/docs/chunk.py`); changed text adds a
version and queues the old chunks for deletion. A file loaded without its address and given again with
`--source-url` keeps its document and gets the address. The
indexer embeds with BGE-M3 (GPU in fp16 if torch sees CUDA, otherwise CPU; the model, about
2.3 GB, downloads on first use) and keeps no text in Qdrant: text and citations come from
Postgres by chunk id. A scanned PDF has no text layer and is reported as `no_text`.

`TRADE_NEWS` (RSS, excerpts of 300 characters, no article pages fetched) uses the same path once
a feed is added to its connector config and its domain to `allow_domains`.

### Which legal texts are in force

`registry/legal_register.yaml` lists the rules-of-origin circulars with their issue and effective
dates (each read on the page in its `source_url`) and which text amends or repeals which. Load it,
and see the status on a day:

```powershell
python -m mi.docs.legal_register                     # load the file, show status today
python -m mi.docs.legal_register --as-of 2026-01-01  # status on another day
```

A loaded document is tied to its register row by its number, read from "Số: 14/2026/TT-BCT" near
the top of the text or from a file name such as `EVFTA_14-2026_TT-BCT.pdf`. The gateway's
`search_documents` leaves out texts repealed or not yet in force on `as_of` (default today) unless
`include_expired` is set. A question that names EVFTA, CPTPP, RCEP or UKVFTA (or the `agreement` argument)
is searched in that agreement's texts, each agreement on its own, and up to 2 extra hits bring the texts that
amend or are amended by a hit (`related`). Every hit carries `doc_number` and `legal_status`. To add a text,
add it to the YAML file and run the loader again.

## Retrieval Gateway (MCP server)

Agents read data only through the gateway's four tools, run as `mi_app` so row-level
security applies, and only from datasets that may be used now (`catalog.can_fetch`):

| Tool | Returns |
| --- | --- |
| `list_datasets(topic)` | usable datasets, the periods and documents they cover, how they may be quoted and cited |
| `query_metric(metric, partner, commodity, flow, period_from, period_to, frequency, dataset, dimensions)` | trade flows (`metric="trade"`) or an indicator, with release date, preliminary flag and evidence id |
| `search_documents(query, k, dataset)` | passages with title, pages, section, url and evidence id; text follows the dataset's retention |
| `get_evidence(evidence_id)` | what the evidence supports, its source and locator, the quote where allowed, a citation line |

Set `MI_GATEWAY_DSN` in `.env` to a login that acts as `mi_app` (`infra/dev_logins.sql`, `app_pw`), then:

```powershell
python -m mi.gateway.smoke                                   # the tools through MCP, in one process
python -m mi.gateway.smoke --search "quy tắc xuất xứ hàng dệt may"
npx @modelcontextprotocol/inspector python -m mi.gateway     # try the tools by hand (needs Node.js)
```

Each call is written to `ops.audit_events` (tool, arguments, rows, milliseconds); a server
process allows `MI_GATEWAY_MAX_CALLS` calls (default 200).

## Golden set: check the expected answers against the database

`evals/golden/export_w1.yaml` holds the week 1 export questions with their expected
answers. `python -m mi.eval.golden_check` reads every expected number back through the gateway's
`query_metric` (as `mi_app`, so only approved datasets count) and prints PASS, DIFF, MISSING or
PENDING for each:

```powershell
python -m mi.eval.golden_check
python -m mi.eval.golden_check --only EXP-03
python -m mi.eval.golden_check --retrieval      # also search each FTA question (Qdrant and the embedder)
```

`evals/golden/fta_w1.yaml` holds 15 rules-of-origin questions, each with the day it is
asked (`as_of`) and the legal texts its answer rests on (`expected_doc_numbers`). With `--retrieval`
each question goes through `search_documents` as of that day, and every expected text in force then
must be among the hits: PASS, PARTIAL, MISS, or NOT_LOADED when the text is not loaded yet.

## What was tested, and what was not

Tested on PostgreSQL 16 (Linux): `db/build_db.sh` and `infra/db_init.sh` built the
database with 14 of 14 checks passing; a second run skipped the build; the reference
loader ran twice with the same result; the registry diff reported 0 differences; the
GitHub Actions workflow passed on pull request 2. `docker compose config` passed.

Not tested yet: starting the containers (no Docker engine where this was written),
the MinIO AIStor image, `qdrant_init.py` against a live service, and `build_db.ps1` on Windows.
Please send any error line back.

## Reference data (`db/reference/`)

`db/seeds/load_reference_csv.sql` loads these CSV files during the build and can be run again at any time (every insert is an upsert). Run it from the `db/` folder, because the file paths are relative:

```
cd db
psql -X -v ON_ERROR_STOP=1 -d mi -f seeds/load_reference_csv.sql
```

| File | Content | State |
|---|---|---|
| `vn_provinces_2025.csv` | 34 provinces and cities from 1 Jul 2025, codes from QĐ 19/2025/QĐ-TTg | filled |
| `vn_provinces_2008.csv` | 63 provinces, valid 1 Aug 2008 to 30 Jun 2025 | filled |
| `vn_province_crosswalk_2025.csv` | old code to new code under NQ 202/2025/QH15; provinces merged whole, weight 1 | filled |
| `hs_codes.csv` | `system_code,code,name_en,name_vi,level,parent_code`, for example `HS2022,090111,...,6,0901` | header only: fill from the official HS 2022 list in week 0 |
| `vsic_2025.csv` | `code,name_vi,name_en,level,parent_code` | header only: fill from QĐ 36/2025/QĐ-TTg in week 0 |

Commune-level units (3,321 from 1 Jul 2025) are not loaded; add them only if a source reports below province level. Check the province files against the official text once in week 0; the build refuses to load anything other than 34 current and 63 old provinces.

## Viet Nam export baseline (2022–2025)

`vn_export_long.csv` (1,588 figures from Customs, MOIT, NSO and UN Comtrade) loads into
`obs.trade_flows` with `db\load_vn_export_baseline.ps1 -Csv <path>` on Windows or
`db/load_vn_export_baseline.sh <path>` elsewhere. It stops until the sources are approved unless
you pass `-AllowPending` or `ALLOW_PENDING=1`. Details, mapping and an example query are in
`db/loaders/vn_export_baseline/README.md`.

## CI

`.github/workflows/db-checks.yml` builds the database on PostgreSQL 16.15 for every pull request and push to `main`, runs the 14 checks, the registry diff and the export baseline loader test, and compiles the Python files. A red check means a migration, seed or registry entry broke something; fix it before merging.
