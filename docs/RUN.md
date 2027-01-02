# Run the data foundation locally

 Written for Windows (PowerShell); the commands are the same
on Linux and macOS, except where noted.

The setup has two parts:

| Part | Runs on | Built by |
|---|---|---|
| PostgreSQL database `mi` | the PostgreSQL installed on your machine (16 or 17) | `db\build_db.ps1` |
| Qdrant and MinIO | Docker | `docker compose up -d` |

PostgreSQL is not in `docker-compose.yml`, so Docker never starts a second PostgreSQL
or competes for port 5432. The database is built from SQL files in a fixed order, then 14
checks that must all say PASS. CI builds it on PostgreSQL 16; it also runs on PostgreSQL 17.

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

```powershell
powershell -ExecutionPolicy Bypass -File .\db\build_db.ps1            # builds database "mi"
```

`build_db.ps1` creates the database in UTF-8, runs the files in order, stops at the
first error, runs the 14 checks, then creates the logins from the `MI_*_PASSWORD` values
in `.env`. Use `-Db mi_dev` for another name and `-SkipLogins` to skip the logins. If the
database already exists it skips the build, so drop it first to rebuild: `dropdb mi`.

On Linux or macOS: export the `PG*` settings and any `MI_*_PASSWORD` values, then
`MI_DB=mi bash infra/db_init.sh` (or `make db`) does the build, the checks and the logins.

The files and their order are in the script. The order matters: each file uses tables from the ones before it, and
the grants come last. If one fails, drop the database and build again.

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
| apply a new migration to an existing database | see "Update a database you already built" |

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

## Update a database you already built

Run the migrations your database does not have yet, in order. From 0006 on they are safe to run again and leave
your loaded data as it is, so when in doubt run them all:

```powershell
cd db
$env:PGCLIENTENCODING = "UTF8"
Get-ChildItem migrations\*.sql | Where-Object Name -ge "0006" | Sort-Object Name | ForEach-Object {
  psql -X -q -v ON_ERROR_STOP=1 -d mi -f "migrations/$($_.Name)"
  if ($LASTEXITCODE -ne 0) { throw "$($_.Name) failed" }
}
psql -X -v ON_ERROR_STOP=1 -d mi -f seeds/load_reference_csv.sql
```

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
| Use OpenAI for every role | `MI_LLM_PROVIDER=openai` and fill `OPENAI_API_KEY` |
| OpenAI for the agents, judge on NIM | `MI_LLM_PROVIDER=openai` and `MI_JUDGE_PROVIDER=nim`, with both keys |
| Use Claude for every role | `MI_LLM_PROVIDER=anthropic` and fill `ANTHROPIC_API_KEY` (then `pip install anthropic`) |
| Use Ollama on this machine for every role | `MI_LLM_PROVIDER=ollama` (no key; first `ollama pull qwen3.5:4b`) |
| Go back to NIM | `MI_LLM_PROVIDER=nim` |
| Local agent, judge still on NIM | `MI_LLM_PROVIDER=ollama` and `MI_JUDGE_PROVIDER=nim` |
| Put only the judge on Claude | `MI_JUDGE_PROVIDER=anthropic` (same for `MI_AGENT_PROVIDER`, `MI_WORKER_PROVIDER`) |
| Use another NIM model | edit `NIM_AGENT_MODEL`, `NIM_WORKER_MODEL` or `NIM_JUDGE_MODEL` |

With Ollama, set the Windows environment variable `OLLAMA_CONTEXT_LENGTH=16384` and restart Ollama:
its OpenAI-style API cannot set the context length per request, and a short one cuts the retrieved
passages without an error. A 4B model is meant for trying things out; keep the judge on NIM so eval
scores stay comparable.

When a model refuses (429), hangs for 40 seconds, is gone or answers in a wrong form, the next one in
`config/models.yaml` takes over, and a line under the answer names both. The model that failed is asked last for the next
2 minutes. When all are busy, the system waits 15 seconds and asks them once more. Every model in that file is of the
same provider as the one in `.env`: no question goes to another provider by itself. `agent-check` uses one model only.

Then check that each role answers:

```powershell
python scripts\llm_check.py
```

It prints the model of each role and those that may take over, then `OK` or `FAIL` with the error for each: a short answer, then what
the agents need from that role: JSON that follows a schema (agent, judge) or a tool call (worker). With OpenAI keep
`gpt-6-luna` as the worker: the larger GPT-6 models do not call tools through this API.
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

All 9 week 1 datasets (7 + `TRADE_NEWS` + `WEB_SEARCH`) are `PENDING_REVIEW`, and `catalog.can_fetch()` is false
for each. For each dataset, read the source's terms, then as the reviewer:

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
python -m mi ingest --dataset WB_WDI_TRADE_VN --dataset UNCOMTRADE_PARTNER_MIRROR --dataset UNCOMTRADE_VN_REPORTED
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
python -m mi ingest --dataset VN_CUSTOMS_TRADE_MONTHLY --dataset VN_CUSTOMS_TRADE_HALFMONTH `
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
`src/mi/data_pipeline/infrastructure/sources/customs.py` and a migration; a country not yet mapped is skipped and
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

## Main files

| Path | Purpose |
| --- | --- |
| `docker-compose.yml`, `.env.example`, `Makefile` | Qdrant and MinIO in Docker, settings and commands |
| `db/build_db.sh`, `db/build_db.ps1` | build the database in order, then run the checks |
| `db/migrations/`, `db/seeds/`, `db/reference/`, `db/roles_and_grants.sql`, `db/checks/check_db.sql` | schema, data, roles and the 14 checks |
| `infra/db_init.sh`, `infra/dev_logins.sql` | Linux and macOS build, then optional logins |
| `infra/qdrant_init.py`, `infra/tools.Dockerfile` | Qdrant collection and the small Python image |
| `registry/w1_export.yaml`, `registry/sectors.yaml`, `scripts/registry_diff.py` | reviewed registry of the datasets and its check |
| `registry/sector_figures.yaml` | figures for maritime, e-commerce and food service, each with its sentence and page |
| `scripts/windows/` | Windows entry points, below |
| `src/mi/` | the Python package; its layers are in `docs/architecture.md` |

### Windows scripts

Each finds `psql`, reads `.env` and can be run again. Run with
`powershell -ExecutionPolicy Bypass -File .\scripts\windows\<name>`:

| Script | What it does |
| --- | --- |
| `refresh_data.ps1` | runs `load_world_bank`, `setup_gateway`, `load_fta_documents` and `load_comtrade`, loads new Customs tables from `data\customs\new`, checks 2024 to 2026 coverage, runs the golden sets; log in `logs\` |
| `load_world_bank.ps1` | the 7 World Bank indicators |
| `load_comtrade.ps1` | UN Comtrade, Viet Nam's and the partners' reports, exports and imports; prints totals and how much of them the HS chapters add up to |
| `load_customs.ps1` | Customs exports and imports from January 2024: downloads 015.T, 020.T, 016.T and 021.T (slowly, at most 200 requests a day; run again to continue, or each month for the new tables), loads them, prints `db/checks/customs_coverage.sql`. `-Flow M` or `-Flow X` for one side. Ends with the golden set |
| `load_sectors.ps1` | figures of maritime, e-commerce and food service; asks once to approve the sources; ends with their golden set |
| `check_data.ps1` | changes nothing: what each source holds (`db/checks/sectors.sql`), whether every text is in Qdrant, the golden numbers |
| `setup_gateway.ps1` | the `mi_app_login` login and a test of the gateway tools |
| `load_fta_documents.ps1` | loads and embeds the texts in `data\docs\fta`, then the FTA golden set |

`load_customs`, `load_comtrade` and `refresh_data` start Docker Desktop and run `docker compose up -d` themselves
when MinIO or Qdrant is not running, and stop before any download when that fails.

`refresh_data.ps1` does not fetch the NSO monthly report. For that:
`python -m mi ingest --dataset VN_NSO_SOCIOECON_MONTHLY`.

## Figures of the other industries

Maritime, e-commerce and food service (migrations 0021 to 0025). The assistant answers from them, also in one question:
`python -m mi ask "Năm 2025, container qua cảng và doanh số các sàn tăng bao nhiêu?"`. It first says which industries it
took the question for.

| Dataset | What | From |
|---|---|---|
| `WB_WDI_SECTORS` | containers, shipping connectivity (until 2021), internet users; six ASEAN countries | World Bank API |
| `VN_NSO_SOCIOECON_MONTHLY` | retail sales with growth, freight; month and year to date | the monthly report of week 1 |
| `VN_PORT_FIGURES`, `VN_VPA_CONTAINER_FIGURES`, `VN_ECOMMERCE_FIGURES`, `VN_NSO_RETAIL_FIGURES` | totals that an agency gives in a sentence | `registry/sector_figures.yaml` |
| `VN_METRIC_ECOM_FIGURES`, `VN_YOUNET_ECOM_FIGURES`, `VN_IPOS_FNB_FIGURES` | estimates of data companies: sales on four platforms, food service. Metric and YouNet ECI differ: never mix them | the same file |

```powershell
python -m mi ingest --dataset WB_WDI_SECTORS --dataset VN_NSO_SOCIOECON_MONTHLY
python -m mi ingest --dataset VN_PORT_FIGURES --file registry\sector_figures.yaml      # the same for the other *_FIGURES
python -m mi golden-check --file evals\golden\sectors_w2.yaml
```

`scripts\windows\load_sectors.ps1` does all of it, with the 23 NSO reports in `registry/nso_reports.txt`. To look at the
figures, open `db/checks/sectors.sql`: ten queries, each runs alone.

A new figure: add its page, sentence and number to `registry/sector_figures.yaml` and run the dataset again. A number that
its sentence does not have is skipped. Growth is stored as published: do not divide two published totals, because the
agencies revise the base year and change what they count.

To correct a note, page or date, or to move or take out a figure, change the file and run the dataset again. The old row
stays in the database as history and is not used in answers. When a line of the file is skipped, nothing is withdrawn.

## Documents: FTA texts into doc.* and Qdrant

`python -m mi check-documents --folder data\docs\fta` compares the files, the database and the points in Qdrant itself, and
names what is missing or left over.

`python scripts/fetch_fta_texts.py` downloads the circulars listed in `registry/fta_sources.yaml`,
checks each one (number, length, articles) and writes `sources.txt`; scans move to `data\docs\fta_scan`.
Or by hand: save the texts (PDF, .docx, HTML or text; save an old .doc as .docx) into `data\docs\fta\`
and load them, with the address each came from:

```powershell
python -m pip install -e .[embed]          # BGE-M3 through FlagEmbedding; brings torch
python infra\qdrant_init.py                # once: collection mi_chunks_v1 and alias mi_chunks
python -m mi ingest --dataset VN_LEGAL_FTA_TEXTS --file "data\docs\fta\TT-11-2020-TT-BCT.pdf" --source-url "https://..."
python -m mi index                         # embeds the new chunks and writes them to Qdrant
python -m mi search "quy tắc xuất xứ hàng dệt may trong EVFTA"
python -m mi compare-search                # the golden questions by meaning, by words, and by both as the agent does
python -m mi compare-search --rerank       # also with a reranker; downloads 2.3 GB once
```

The runner splits each text by chapter and article (tables keep their header row on every
chunk), writes `doc.documents`, a version, the chunks and one evidence row per chunk with its
pages, section and character span, and queues the chunks in `ops.index_outbox`. The same file
again adds nothing, unless the chunker changed since (`CHUNKER` in `src/mi/data_pipeline/domain/chunking.py`); changed text adds a
version and queues the old chunks for deletion. A file loaded without its address and given again with
`--source-url` keeps its document and gets the address. The
indexer embeds with BGE-M3 (GPU in fp16 if torch sees CUDA, otherwise CPU; the model, about
2.3 GB, downloads on first use) and keeps no text in Qdrant: text and citations come from
Postgres by chunk id. A scanned PDF has no text layer and is reported as `no_text`.

**Single scanned pages.** Two circulars (11/2020 and 14/2026, both EVFTA) have a last page that is only a picture: the
articles on implementation and the date they take effect. `registry/page_texts.yaml` holds the text of such a page,
typed from the scan and compared with it by a person, for the file with that SHA-256 only. `ingest` uses it when the page
itself gives no text, and the name of the parser in `doc.document_versions` then ends in `+typed:23`.

**Reranker.** With `MI_RERANKER=bge` in `.env`, `BAAI/bge-reranker-v2-m3` reads the question together with each of the 20
best passages and puts them in a new order. It is off by default. Turn it on when `compare-search --rerank` shows that it
finds more on your machine and that the time of a search is worth it: without a GPU it takes seconds for each search, and
one question makes several.

`TRADE_NEWS` (RSS, excerpts of 300 characters, no article pages fetched) uses the same path once
a feed is added to its connector config and its domain to `allow_domains`.

### Which legal texts are in force

`registry/legal_register.yaml` lists the rules-of-origin circulars with their issue and effective
dates (each read on the page in its `source_url`) and which text amends or repeals which. Load it,
and see the status on a day:

```powershell
python -m mi legal-register                     # load the file, show status today
python -m mi legal-register --as-of 2026-01-01  # status on another day
```

A loaded document is tied to its register row by its number, read from "Số: 14/2026/TT-BCT" near
the top of the text or from a file name such as `EVFTA_14-2026_TT-BCT.pdf`. The gateway's
`search_documents` leaves out texts repealed or not yet in force on `as_of` (default today) unless
`include_expired` is set. A question that names one of the 11 agreements in `mi.shared.domain.legal`, or its
certificate ("C/O mẫu E" is ACFTA), or the `agreement` argument, is searched in that agreement's texts, each agreement on its own, and up to 2 extra hits bring the texts that
amend or are amended by a hit (`related`). A question that names an HS code also gets the rule for it or its chapter. With `markets`, texts whose title in the register names other countries
only are left out. Every hit carries `doc_number` and `legal_status`. To add a text,
add it to the YAML file and run the command again.

## Retrieval Gateway (MCP server)

Agents read data only through the gateway's tools, run as `mi_app` so row-level
security applies, and only from datasets that may be used now (`catalog.can_fetch`):

| Tool | Returns |
| --- | --- |
| `list_datasets(topic)` | usable datasets, the periods and documents they cover, how they may be quoted and cited |
| `find_codes(text)` | the commodity groups and countries a Vietnamese text names, as codes for `query_metric` |
| `find_indicators(sectors)` | the indicators of maritime, e-commerce and food service that have figures, with unit, countries and periods |
| `query_metric(metric, partner, commodity, flow, period_from, period_to, frequency, dataset, dimensions)` | trade flows (`metric="trade"`) or an indicator, with release date, preliminary flag and evidence id |
| `search_documents(query, k, dataset)` | passages with title, pages, section, url and evidence id; text follows the dataset's retention |
| `get_evidence(evidence_id)` | what the evidence supports, its source and locator, the quote where allowed, a citation line |
| `search_web(query)` | excerpts from reviewed official sites, marked `reviewed: false`, with url and evidence id; only the address, time and fingerprint are stored |
| `read_web_page(url, query)` | the passages about the question from one page of those sites, when the excerpt of `search_web` stops short; counts as a search of the day |

A client that reads without calling a tool finds the datasets as the resource `mi://datasets`.

Set `MI_GATEWAY_DSN` in `.env` to a login that acts as `mi_app` (`infra/dev_logins.sql`, `app_pw`), then:

```powershell
python -m mi gateway-smoke                                   # the tools through MCP, in one process
python -m mi gateway-smoke --search "quy tắc xuất xứ hàng dệt may"
npx @modelcontextprotocol/inspector python -m mi gateway     # try the tools by hand (needs Node.js)
```

**Agents through MCP.** By default the agents call the gateway inside the same process. With `MI_GATEWAY=mcp` in `.env`
they start `python -m mi gateway` as a server of its own and reach it through `langchain-mcp-adapters`, with the same
tools, budgets and answers. `python -m mi mcp-check` shows the tools a model would see, a call that works, two that are
refused, what happens without a server, and the time of a call both ways.

Each call is written to `ops.audit_events` (tool, arguments, rows, milliseconds); a server
process allows `MI_GATEWAY_MAX_CALLS` calls (default 200).

## Ask a question

```powershell
python -m mi ask "Xuất khẩu cà phê 11 tháng năm 2026 tăng hay giảm so với cùng kỳ, xét cả lượng và giá trị?"
```

It needs `MI_GATEWAY_DSN` and the key of the provider in `MI_LLM_PROVIDER`. It answers questions about value, weight and
average price by commodity and market, for one month, the first months of a year or a whole year, alone or against the
same period of another year; lists of the largest markets or groups of goods, of those that grew most or fell; shares;
and the part of foreign-invested companies, which Customs gives for all goods together only. It also answers questions about rules of origin from the loaded FTA texts, which need Qdrant and the
embedding model. For anything else it says what is missing. `--why` also prints the sentences of the model that were
refused.

When the loaded data has no answer, it searches the web and shows what it finds under "Từ web, chưa kiểm duyệt".
This needs `TAVILY_API_KEY` in `.env` and the dataset `WEB_SEARCH` approved (Before the first fetch, above). The sites
and the searches allowed in a day (40, at 2 Tavily credits each) are in `catalog.access_policies`. `--no-web` leaves
the web out.

One question has 3 minutes. When they are over, or one agent fails or uses up its budget, the parts that are ready are shown with a note
on what is missing.

## Chat

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\windows\setup_chat.ps1    # once: where the history is kept
python -m mi chat
```

A question may lean on the last three ("còn sang Đức?"); the chat prints how it was read. `/lichsu` lists the latest
questions, `/xem 2` shows an answer again, `/mo 2` goes on with the conversation of question 2, also days later, `/moi`
starts a new conversation, `/thoat` ends. `/nho tôi làm xuất khẩu cà phê sang EU` keeps a note for every conversation,
`/nho` lists the notes and `/quen 1` deletes one. The embedding model loads
once for the whole chat.

Every question is kept in `research.research_runs` with its steps (`agent_steps`), tool calls (`tool_calls`), sentences
(`claims`), the evidence behind each sentence (`claim_evidence`) and tokens (`ops.llm_usage`), for the tenant and user in
`MI_TENANT_ID` and `MI_USER_ID`. Without them the chat works and keeps nothing.

With `LANGSMITH_API_KEY` set, every step, model call and token count goes to the LangSmith project
`LANGSMITH_PROJECT`. Keys, passwords, email addresses and phone numbers in a question are covered before they are sent.
Leave the key empty to send nothing.

## Write a market brief

```powershell
python -m mi brief "Xuất khẩu cà phê của Việt Nam 11 tháng năm 2026"
python -m mi brief --resume 20270101-093000        # the number that the first command printed
python -m mi compare-parallel                      # is it faster side by side? about 20 minutes
```

The model plans 3 to 6 questions from what is loaded, the agents answer up to three at a time (`--at-once`), and the
brief is a Markdown file in `data/briefs` with a summary, a section for each question and numbered sources. It begins
with how many questions the loaded data answers in full, in part, or not at all. Press Ctrl+C
or lose the connection, and `--resume` goes on with the steps that were not finished. On a brief that is complete it
asks again only the questions without an answer.

`compare-parallel` answers the fixed questions of `evals/golden/briefs_w2.yaml` three times side by side and three times
one by one, counts the calls that the server refused (429), and keeps every timing in `logs/parallel_*.jsonl`.

## Compare trade between two years

```powershell
python -m mi trade "cà phê"                              # exports, this year against the same months of last year
python -m mi trade "dệt may sang Nhật Bản" --year 2026
python -m mi trade "xăng dầu" --imports --year 2025 --against 2024
```

No model is used. Every number in the answer comes from the database or is calculated from numbers that do, and the
sources are listed under it. It needs `MI_GATEWAY_DSN`.

## Golden set: check the agent

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\windows\agent_check.ps1     # everything below, with one log
python -m mi route-check                              # only the first step: which agents, which industries
python -m mi agent-check --judge                      # 50 questions, one answer after another
python -m mi agent-check --only EXP-03 --only MIX     # one question, and a group
python -m mi cost logs\agent_check_<time>.jsonl       # tokens, cost of a question, a month, first-year ROI
python -m mi ragas logs\agent_check_<time>.jsonl      # faithfulness and context recall of 5 answers about texts
```

`evals/golden/agent_expect.yaml` holds the signs of a right answer: numbers and names it must have, and must not have.
`agent-check` looks for them and says ĐẠT, SAI, CHƯA CÓ (the agent said that the data is missing although an answer was
expected) or LỖI (the model did not answer). The web is left out, so that an answer rests on the loaded data only.
`--judge` lets the judge model read each answer next to the approved one; only where it disagrees with the signs is that
printed, for a person to look at. `--keep <file> --resume` goes on after a stop.

`cost` takes tokens and the share of right answers from that file, and prices and assumptions from `evals/costs.yaml`.
Every assumption there is marked `assumed`; `--minutes-by-hand` replaces the most important one after an interview.

## Golden set: check the expected answers against the database

`evals/golden/export_w1.yaml` holds the week 1 export questions with their expected
answers. `python -m mi golden-check` reads every expected number back through the gateway's
`query_metric` (as `mi_app`, so only approved datasets count) and prints PASS, DIFF, MISSING or
PENDING for each:

```powershell
python -m mi golden-check
python -m mi golden-check --only EXP-03
python -m mi golden-check --retrieval      # also search each FTA question (Qdrant and the embedder)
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
