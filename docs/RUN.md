# Run the data foundation locally

Draft by Claude, 2026-12-17. Stack as decided on 17 Dec: PostgreSQL 16, Qdrant and
MinIO in docker compose. The full design is in the Doc "Market Intelligence:
responsibilities, data architecture review and multi-source collection practices",
sections 6 to 9.

## What you need

- Docker with the compose plugin, and make (on Windows without make, see the last section).
- About 2 GB of disk for the images.

## Steps

```bash
make env      # creates .env from .env.example; set every password in it
make up       # starts postgres, qdrant, minio (ports on 127.0.0.1 only)
make init     # builds the database, creates the buckets and the Qdrant collection
make gaps     # what each week 1 dataset still lacks before it may be fetched
```

`make init` is safe to run again: the database build is skipped if the database
exists, buckets and the collection are only created when missing.

## What each step does

| Step | Runs | Result |
| --- | --- | --- |
| `make db` | `infra/db_init.sh` in a postgres:16.15 container | `db/build_db.sh`: migrations 0001 to 0005, seeds, week 1 export catalog, reference CSVs from `db/reference/`, roles; then `db/checks/check_db.sql` (14 checks); then optional logins from `infra/dev_logins.sql` |
| `make buckets` | `infra/minio_init.sh` with aws-cli | private buckets `mi-raw`, `mi-parsed`, `mi-archive`, `mi-tenant`; versioning on raw, archive and tenant |
| `make qdrant` | `infra/qdrant_init.py` | runs `infra/qdrant_collections.py` once: `mi_chunks_v1`, alias `mi_chunks`, payload indexes |
| `make check` | `db/checks/check_db.sql` | the 14 checks again, inside a transaction that rolls back |
| `make registry-diff` | `scripts/registry_diff.py` | compares `registry/w1_export.yaml` with the catalog, read only; exit 1 on any difference |

## Logins

`db/roles_and_grants.sql` creates four group roles without passwords. For local work,
set `MI_APP_PASSWORD`, `MI_INGEST_PASSWORD`, `MI_REVIEWER_PASSWORD` or
`MI_READONLY_PASSWORD` in `.env` before `make db`, and the matching login
(`mi_app_login` and so on) is created. Each login switches to its group role when
it connects, because the ingest role's BYPASSRLS is not inherited. The app sets
`app.tenant_id` per session so row-level security applies.

## Before the first fetch

All 7 week 1 datasets are `PENDING_REVIEW`, and `catalog.can_fetch()` is false for
each. For each dataset, read the source's terms, then as the reviewer:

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
| `infra/minio_init.sh` | buckets for the raw, parsed, archive and tenant zones |
| `infra/qdrant_init.py`, `infra/qdrant_collections.py`, `infra/tools.Dockerfile` | Qdrant collection and the small Python image |
| `registry/w1_export.yaml` | reviewed registry of the 7 week 1 datasets, same values as the seed |
| `scripts/registry_diff.py` | registry vs catalog check for CI |
| `src/mi/connectors/contract.py` | connector protocol, raw object key, retention trim, `can_fetch` helper |

## What was tested, and what was not

Tested here on PostgreSQL 16.15: `infra/db_init.sh` built the database and 9 of 9
checks passed; a second run skipped the build; the logins connected and took their
group roles (the app login was refused an insert into a table it may not write);
`registry_diff.py` reported 0 differences, and found a changed value when one was
edited; the helpers in `src/mi/connectors/contract.py` ran. `docker compose config`
passed.

Not tested here, because this machine has no Docker engine or Qdrant: starting the
containers, `minio_init.sh`, and `qdrant_init.py` against a live Qdrant.

Two things to watch on first start:

- MinIO stopped publishing images on Docker Hub; the default here is
  `chainguard/minio:latest`. If MinIO logs a permission error on `/data`, add
  `user: "0:0"` under the minio service, or set `MINIO_IMAGE` to another
  S3-compatible image. Pin the image digest once it works.
- Qdrant is pinned to v1.12.6 to match qdrant-client 1.12.1, which
  `qdrant_collections.py` was written against. Moving both up together is fine.

## Windows with PostgreSQL installed natively

1. Install PostgreSQL 16 with the Windows installer and add `C:\Program Files\PostgreSQL\16\bin` to PATH.
2. Copy `.env.example` to `.env` in the repo root and fill in the `MI_*_PASSWORD` values you want logins for.
3. Build the database (UTF-8, same 8 files and checks as `db/build_db.sh`, then the logins):

```
powershell -ExecutionPolicy Bypass -File .\db\build_db.ps1
```

4. Start only Qdrant and object storage in Docker (the compose `postgres` service would clash with the native server on port 5432):

```
docker compose up -d qdrant minio
docker compose --profile init run --rm minio-init
docker compose --profile init run --rm qdrant-init
```

`db/build_db.ps1` has not been run on Windows yet; it mirrors `db/build_db.sh`, which passed all 14 checks on PostgreSQL 16.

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
