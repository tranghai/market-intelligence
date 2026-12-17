# Run the data foundation locally

Draft by Claude, 2026-12-17. Two ways to get a working database, written for Windows
(PowerShell). The commands are the same on Linux and macOS, except where noted.

| | Path 1: Docker Compose | Path 2: SQL files on your own PostgreSQL |
|---|---|---|
| What you get | PostgreSQL 16, Qdrant and MinIO from one command; you create the 4 buckets once by hand | the PostgreSQL database only; Qdrant and storage come from Docker or elsewhere |
| You need | Docker Desktop | PostgreSQL 16 for Windows (psql on PATH) |
| Use it when | you want the whole stack, or a clean rebuild in a minute | you already run PostgreSQL on Windows, or want to see each file run |

Both paths build the same database: 10 files in a fixed order, then 14 checks that must
all say PASS.

## Before either path

1. Clone the repo. The file `.gitattributes` keeps Linux line endings in the `.sh`, `.sql`
   and `.csv` files, which the containers need. If you cloned before this file was added,
   the simplest fix is a fresh clone. Or, inside the repo, with no uncommitted changes
   you want to keep (the reset throws them away; `.env` is not touched):

   ```powershell
   git pull
   git rm -r --cached -q .
   git reset --hard
   ```

2. Create `.env` from the template and set the passwords:

   ```powershell
   Copy-Item .env.example .env
   notepad .env
   ```

   | Setting | What to put |
   |---|---|
   | `POSTGRES_USER`, `POSTGRES_PASSWORD` | owner of the tables (Path 1 creates it; Path 2 uses your own superuser instead) |
   | `POSTGRES_PORT` | `5432`, or `5433` if PostgreSQL for Windows already uses 5432 |
   | `MI_APP_PASSWORD` and the other three `MI_*_PASSWORD` | fill the ones you want a login for; an empty one is skipped |
   | `QDRANT_HTTP_PORT`, `QDRANT_GRPC_PORT` | `6333` and `6334`, or other free ports (for example `6343`, `6344`) if another Qdrant already uses them |
   | `MINIO_ROOT_USER`, `MINIO_ROOT_PASSWORD` | object storage admin; the password needs at least 8 characters |
   | `MINIO_IMAGE` | leave as is (MinIO AIStor); it needs the free license file at `infra/minio.license` (request it at https://min.io/pricing) |
   | passwords with `$` | wrap the value in single quotes, for example `'abc$def'`, or Compose drops the `$` part |

   `.env` is in `.gitignore`. Never commit it.

---

## Path 1: one Docker Compose command

### Run

From the repo root:

```powershell
docker compose up -d
```

That one command:

1. starts `postgres` (16.15), `qdrant` (v1.12.6) and `minio`, with every port bound to 127.0.0.1;
2. runs two setup jobs, each of which exits when it is done:

| Job | Runs | Result |
|---|---|---|
| `db-init` | `infra/db_init.sh`, which calls `db/build_db.sh` | database `mi` built from the 10 files, 14 checks, then the logins you set in `.env` |
| `qdrant-init` | `infra/qdrant_init.py` (builds a small Python image the first time) | collection `mi_chunks_v1`, alias `mi_chunks`, payload indexes |

The first run downloads about 2 GB of images, so it takes a few minutes.

### Check that it worked

```powershell
docker compose ps -a
```

`postgres`, `qdrant` and `minio` should be `running`; `db-init` and `qdrant-init`
should be `exited (0)`. Then:

```powershell
docker compose logs db-init       # ends with 14 rows that say PASS
docker compose logs qdrant-init   # "alias mi_chunks -> mi_chunks_v1"
```

Open a SQL prompt inside the container:

```powershell
docker compose exec postgres psql -U mi_owner -d mi
```

(use your `POSTGRES_USER` if you changed it). Try `SELECT dataset_code, gaps FROM catalog.v_registry_gaps;`.

| Service | Address from Windows |
|---|---|
| PostgreSQL | `localhost:5432` (or your `POSTGRES_PORT`), database `mi` |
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

### Later

| To | Run |
|---|---|
| stop, keep the data | `docker compose down` |
| start again | `docker compose up -d` (the setup jobs run again and skip what exists) |
| run the 14 checks again | `docker compose run --rm --entrypoint psql db-init -X -v ON_ERROR_STOP=1 -d mi -f /work/db/checks/check_db.sql` |
| compare the registry with the catalog | `docker compose run --rm --build tools python scripts/registry_diff.py registry/w1_export.yaml` |
| rebuild from nothing (deletes all local data) | `docker compose down -v`, then `docker compose up -d` |
| apply a new migration to an existing database | rebuild from nothing for now; there is no migration runner yet |

On Linux and macOS, `make up`, `make check`, `make registry-diff` and `make destroy` do the same.

### If something fails

| You see | Cause and fix |
|---|---|
| `db-init exited (1)`, log shows `$'\r': command not found` | Windows line endings: do step 1 of "Before either path", then rebuild |
| `ports are not available` or `driver failed programming external connectivity` for Qdrant | another container already uses 6333 or 6334 (`docker ps --filter publish=6333`): set `QDRANT_HTTP_PORT` and `QDRANT_GRPC_PORT` in `.env` to free ports, then `docker compose up -d` |
| `port is already allocated` on 5432 | PostgreSQL for Windows is running: set `POSTGRES_PORT=5433` in `.env` |
| `set POSTGRES_USER in .env` | `.env` is missing or not in the repo root |
| MinIO exits at start with a license error | put your AIStor free-tier license (https://min.io/pricing) at `infra/minio.license`, then `docker compose up -d` |
| MinIO does not start, and `infra\minio.license` is a folder | the license file was missing at the first `up`, so Docker created a folder there: `docker compose down`, delete the folder, put the license file there, then `docker compose up -d` |
| a fetch fails with "bucket does not exist" | create the buckets once (see "Create the buckets") |
| a check says FAIL | send the `docker compose logs db-init` output; the database is left as built so you can look |

---

## Path 2: run the SQL files yourself

### Option A: the build script (recommended)

Needs PostgreSQL 16 for Windows with `C:\Program Files\PostgreSQL\16\bin` on PATH, and a
superuser login (for example `postgres`). Set the connection for this PowerShell window:

```powershell
$env:PGHOST = "localhost"
$env:PGPORT = "5432"
$env:PGUSER = "postgres"
$env:PGPASSWORD = "<your postgres password>"   # or use %APPDATA%\postgresql\pgpass.conf
powershell -ExecutionPolicy Bypass -File .\db\build_db.ps1            # builds database "mi"
```

`build_db.ps1` creates the database in UTF-8, runs the 10 files in order, stops at the
first error, runs the 14 checks, then creates the logins from the `MI_*_PASSWORD` values
in `.env`. Use `-Db mi_dev` for another name and `-SkipLogins` to skip the logins. If the
database already exists it skips the build, so drop it first to rebuild:
`dropdb mi`.

On Linux or macOS: export the `PG*` settings and any `MI_*_PASSWORD` values, then
`MI_DB=mi bash infra/db_init.sh` does the build, the checks and the logins.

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
| 9 | `seeds/load_reference_csv.sql` | 34 + 63 provinces and the crosswalk from `reference/*.csv` |
| 10 | `roles_and_grants.sql` | the four group roles and their rights; must run last |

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

### Qdrant and object storage with Path 2

PostgreSQL for Windows already uses port 5432, so start only the other two from Docker,
then create the buckets as in Path 1 ("Create the buckets"):

```powershell
docker compose up -d qdrant minio qdrant-init
```

---

## Logins and tenant security

`db/roles_and_grants.sql` creates four group roles without passwords: `mi_app` (API,
gateway, agents), `mi_ingest` (connectors and loaders, bypasses row-level security),
`mi_reviewer` (approves datasets) and `mi_readonly` (analysts). The logins from `.env` are
`mi_app_login` and so on; each switches to its group role when it connects. The app sets
`app.tenant_id` per session so row-level security applies. Never let the app connect as
the table owner, because row-level security does not apply to the owner.

## Before the first fetch

All 7 week 1 datasets are `PENDING_REVIEW`, and `catalog.can_fetch()` is false for each.
For each dataset, read the source's terms, then as the reviewer:

```sql
SELECT catalog.approve_dataset('WB_WDI_TRADE_VN', '<your app_users id>', 'APPROVED',
       '<terms page you read>', 'Read on <date>');
```

## Where things are

| Path | Purpose |
| --- | --- |
| `docker-compose.yml`, `.env.example`, `Makefile` | the local stack and its commands |
| `db/build_db.sh`, `db/build_db.ps1` | build the database in order, then run the checks |
| `db/migrations/`, `db/seeds/`, `db/reference/`, `db/roles_and_grants.sql`, `db/checks/check_db.sql` | schema, data, roles and the 14 checks |
| `infra/db_init.sh`, `infra/dev_logins.sql` | build once, then optional logins |
| `infra/qdrant_init.py`, `infra/qdrant_collections.py`, `infra/tools.Dockerfile` | Qdrant collection and the small Python image |
| `registry/w1_export.yaml`, `scripts/registry_diff.py` | reviewed registry of the week 1 datasets and its check |
| `src/mi/connectors/contract.py` | connector protocol, raw object key, retention trim, `can_fetch` helper |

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

## CI

`.github/workflows/db-checks.yml` builds the database on PostgreSQL 16.15 for every pull request and push to `main`, runs the 14 checks and the registry diff, and compiles the Python files. A red check means a migration, seed or registry entry broke something; fix it before merging.
