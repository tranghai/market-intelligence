<#
  Build the Market Intelligence database on PostgreSQL 16 for Windows.
  Windows version of db/build_db.sh plus infra/db_init.sh.
  Not run on Windows yet: please report any error line back.

  Usage (from any folder):
    powershell -ExecutionPolicy Bypass -File .\db\build_db.ps1            # database "mi"
    powershell -ExecutionPolicy Bypass -File .\db\build_db.ps1 -Db mi_dev

  Needs: psql.exe and createdb.exe on PATH (for example
  C:\Program Files\PostgreSQL\16\bin). Connection settings come from the usual
  libpq variables (PGHOST, PGPORT, PGUSER, PGPASSWORD) or %APPDATA%\postgresql\pgpass.conf.
  The user that runs it owns the tables; the app must log in with another role
  (see roles_and_grants.sql), or row-level security does not apply.

  Login users: if a .env file sits in the repo root, MI_APP_PASSWORD,
  MI_INGEST_PASSWORD, MI_REVIEWER_PASSWORD and MI_READONLY_PASSWORD are read
  from it, and infra\dev_logins.sql creates mi_app_login and the others.
  An empty password skips that login. Keep .env out of git.
#>
param(
  [string]$Db = "mi",
  [switch]$SkipLogins
)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

# The SQL files are UTF-8 and hold Vietnamese text; without this, psql on
# Windows reads them in the console code page and the text is garbled.
$env:PGCLIENTENCODING = "UTF8"

foreach ($tool in @("psql", "createdb")) {
  if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
    throw "$tool not found. Add the PostgreSQL bin folder to PATH, for example C:\Program Files\PostgreSQL\16\bin"
  }
}

function Invoke-Psql {
  param([string[]]$PsqlArgs)
  & psql @PsqlArgs
  if ($LASTEXITCODE -ne 0) { throw "psql failed (exit $LASTEXITCODE): $($PsqlArgs -join ' ')" }
}

$exists = & psql -X -t -A -d postgres -c "SELECT 1 FROM pg_database WHERE datname = '$Db'"
if ($LASTEXITCODE -ne 0) { throw "Could not connect to PostgreSQL. Check PGHOST, PGPORT, PGUSER and the password." }

if ("$exists".Trim() -eq "1") {
  Write-Host "Database $Db already exists; skipping the build (drop it first to rebuild)."
} else {
  # template0 + UTF8 so the encoding does not follow the Windows code page.
  & createdb --encoding=UTF8 --template=template0 $Db
  if ($LASTEXITCODE -ne 0) { throw "createdb failed for $Db" }

  $files = @(
    "migrations\0001_schema.sql",                 # 10 schemas
    "seeds\seed_reference.sql",                   # units, HS/VSIC, provinces, licences
    "migrations\0002_multi_sector.sql",           # 4 industries, facilities, multi-source grain
    "seeds\seed_sectors.sql",                     # sectors, units, 12 indicators
    "migrations\0003_collection_governance.sql",  # rights, retention, RLS, outbox, pins, lineage
    "migrations\0004_registry_checks.sql",        # registry gaps, can_fetch, approve_dataset
    "seeds\seed_w1_export_catalog.sql",           # week 1 export sources, pending review
    "migrations\0005_coverage_gaps.sql",          # FX, metrics, estimates, relationships, reviews, PDP register, eval
    "migrations\0006_w1_registry_fixes.sql",      # week 1 lags, mirror partners, TRADE_NEWS, narrower legal set
    "migrations\0007_comtrade_vn_partners.sql",   # Comtrade VN-reported: tracked markets only
    "migrations\0008_nso_monthly_report.sql",     # NSO monthly report: listing page
    "migrations\0009_customs_pdf_tables.sql",     # Customs PDF tables: groups, countries, connector
    "migrations\0010_documents.sql",              # FTA texts and news into doc.* and Qdrant
    "migrations\0011_wb_macro_indicators.sql",    # five more World Bank series (exports of goods and services, GDP, FDI)
    "migrations\0012_legal_validity.sql",         # legal texts: register, amendments, repeals, in force on a day
    "migrations\0013_customs_group_hs.sql",       # HS codes in each Customs commodity group (382/QD-CHQ)
    "migrations\0014_evidence_for_numbers.sql",   # an evidence row for every latest number
    "migrations\0015_publisher_names.sql",        # publisher names shown in citations
    "migrations\0016_market_names.sql",           # market names with Vietnamese accents
    "migrations\0017_customs_imports.sql",        # Customs import tables 016.T and 021.T
    "migrations\0018_imports_like_exports.sql",   # Comtrade imports, all HS chapters, half-month imports
    "migrations\0019_mirror_hkg_can.sql",         # Hong Kong and Canada in the Comtrade partner mirror
    "migrations\0020_web_search.sql",             # web search: domains, quota, excerpts
    "migrations\0021_sector_data.sql",            # maritime, e-commerce, food service: indicators and datasets
    "migrations\0022_market_figures.sql",         # Metric, YouNet ECI and iPOS: platform sales and food service
    "migrations\0023_growth_of_indicators.sql",  # which indicator is the published growth of which
    "migrations\0024_indicator_definitions.sql", # what some indicators count, for the model that chooses them
    "migrations\0025_seaport_months.sql",        # seaport cargo also has the first months of a year
    "seeds\load_reference_csv.sql",               # 34 + 63 provinces, crosswalk, HS, VSIC 2025 from db\reference\*.csv
    "roles_and_grants.sql"                         # mi_app, mi_ingest, mi_reviewer, mi_readonly
  )
  foreach ($f in $files) {
    Write-Host "== $f"
    Invoke-Psql @("-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", $Db, "-f", $f)
  }

  Write-Host "== checks\check_db.sql (runs in a transaction and rolls back)"
  Invoke-Psql @("-X", "-v", "ON_ERROR_STOP=1", "-d", $Db, "-f", "checks\check_db.sql")
}

if (-not $SkipLogins) {
  $pw = @{ MI_APP_PASSWORD = ""; MI_INGEST_PASSWORD = ""; MI_REVIEWER_PASSWORD = ""; MI_READONLY_PASSWORD = "" }
  $envFile = Join-Path (Split-Path $PSScriptRoot -Parent) ".env"
  if (Test-Path $envFile) {
    foreach ($line in Get-Content -Path $envFile -Encoding UTF8) {
      if ($line -match '^\s*(MI_(APP|INGEST|REVIEWER|READONLY)_PASSWORD)\s*=\s*(.*)\s*$') {
        $pw[$Matches[1]] = $Matches[3].Trim().Trim('"').Trim("'")
      }
    }
  }
  $any = ($pw.Values | Where-Object { $_ -ne "" }).Count -gt 0
  if ($any) {
    Write-Host "== ..\infra\dev_logins.sql"
    Invoke-Psql @("-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", $Db,
      "-v", "app_pw=$($pw.MI_APP_PASSWORD)",
      "-v", "ingest_pw=$($pw.MI_INGEST_PASSWORD)",
      "-v", "reviewer_pw=$($pw.MI_REVIEWER_PASSWORD)",
      "-v", "readonly_pw=$($pw.MI_READONLY_PASSWORD)",
      "-f", "..\infra\dev_logins.sql")
  } else {
    Write-Host "No MI_*_PASSWORD values in .env; no login users created."
  }
}

Write-Host "Done. Next: approve each week 1 dataset with catalog.approve_dataset(...) after reading its terms."
