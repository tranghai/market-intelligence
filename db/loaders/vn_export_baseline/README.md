# Viet Nam export baseline loader

Draft by Claude, 2026-12-19. Loads `vn_export_long.csv` (Viet Nam exports 2022–2025: totals,
coffee, seafood and 10 commodity groups for 16 markets, 1,588 figures) into `obs.trade_flows`.

The CSV itself is not in this repository: it holds about 1,100 UN Comtrade figures, and the
Comtrade rights row says no redistribution of bulk data. Keep it in the project files and pass
its path to the loader.

## Run it

Windows (PowerShell, from the repo root):

```
powershell -ExecutionPolicy Bypass -File .\db\load_vn_export_baseline.ps1 -Csv D:\SourceCode\market-intelligence\db\data\vn_export_long.csv -Db mi -AllowPending
```

Linux or macOS:

```
db/load_vn_export_baseline.sh path/to/vn_export_long.csv mi
```

Until the five sources are approved the load stops and lists them. To load before approval,
add `-AllowPending` (Windows) or set `ALLOW_PENDING=1`. Views that require `APPROVED`
still leave those rows out.

## What it does

1. `prepare.sql` adds what the CSV needs and can run any number of times: sources `VN_MOIT` and
   `MI_RESEARCH`; datasets `VN_MOIT_XNK_ANNUAL_REPORT`, `VN_NSO_TRADE_ANNUAL` and
   `MI_VN_EXPORT_BASELINE` (all `PENDING_REVIEW`); 7 more Customs commodity groups; 10 more HS
   headings including `TOTAL`; markets HKG, CAN, AUS, TWN and THA.
2. `load_1_stage.sql`, the CSV rows and `load_2_apply.sql` run in one psql session and one
   transaction. Any error loads nothing.
3. The CSV file is registered once as a raw asset of `MI_VN_EXPORT_BASELINE`; the loader prints its
   object key, so the file can be uploaded to the `mi-raw` bucket under that key.
4. One release per source document and year, with the publication date where known.
5. Each figure goes to `obs.trade_flows` under its own source dataset.

| `layer` in the CSV | Dataset | Reporter → partner, flow |
|---|---|---|
| VN_CUSTOMS | VN_CUSTOMS_TRADE_MONTHLY | VNM → market, X |
| MOIT_REPORT | VN_MOIT_XNK_ANNUAL_REPORT | VNM → market, X |
| NSO | VN_NSO_TRADE_ANNUAL | VNM → market, X |
| COMTRADE_VN_REPORTED | UNCOMTRADE_VN_REPORTED | VNM → market, X |
| COMTRADE_MIRROR | UNCOMTRADE_PARTNER_MIRROR | market → VNM, M |

Product codes starting with `G_` map to `VN_CUSTOMS_GOODS` (for example `G_CAFE` → `COFFEE`);
the others are `HS2022` headings. Years become `period_start` 1 January, `period_end` 31 December,
frequency `Y`. Rows with status `so_bo` are stored as preliminary.

Running the same file again changes nothing. If a figure changes in a new version of the file, the
loader stores it as the next revision and keeps the old row with `is_latest = false`.

## Example query

Coffee exports 2025 by market, Viet Nam side:

```sql
SELECT p.code AS market, round(t.trade_value_usd / 1e6, 1) AS million_usd, d.dataset_code
FROM obs.trade_flows t
JOIN ref.geographies r ON r.geo_id = t.reporter_geo_id
JOIN ref.geographies p ON p.geo_id = t.partner_geo_id
JOIN ref.classification_codes c ON c.class_id = t.class_id
JOIN catalog.source_datasets d USING (dataset_id)
WHERE c.system_code = 'VN_CUSTOMS_GOODS' AND c.code = 'COFFEE'
  AND t.period_start = '2025-01-01' AND t.is_latest AND r.code = 'VNM'
ORDER BY 2 DESC;
```

## Tests

`test/test_loader.sh` runs on a freshly built database with 8 made-up rows: it checks the refusal
before approval, the load, the direction of mirror rows, lineage, a second run and a revision.
CI runs it after the build.

Tested on PostgreSQL 16 on Linux, with the full CSV (1,588 rows) and the fixture. The PowerShell
script has not been run on Windows yet.
