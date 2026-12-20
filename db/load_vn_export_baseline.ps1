<#
  Load vn_export_long.csv (Viet Nam exports 2022-2025) into obs.trade_flows on Windows.
  Draft by Claude, 2026-12-19. Windows version of db/load_vn_export_baseline.sh.

  Usage (from any folder):
    powershell -ExecutionPolicy Bypass -File .\db\load_vn_export_baseline.ps1 -Csv C:\data\vn_export_long.csv
    powershell -ExecutionPolicy Bypass -File .\db\load_vn_export_baseline.ps1 -Csv .\vn_export_long.csv -Db mi -AllowPending

  -AllowPending loads the figures before their sources are approved; without it the
  load stops and lists the sources still waiting for catalog.approve_dataset(...).
  Needs psql.exe on PATH; connection from PGHOST, PGPORT, PGUSER, PGPASSWORD or pgpass.conf.
  Runs loaders\vn_export_baseline\prepare.sql, then load_1_stage.sql, the CSV rows and
  load_2_apply.sql in one psql session and one transaction.
#>
# No [Parameter()] or [CmdletBinding()] here: either one adds -Debug, whose alias
# "db" clashes with -Db and stops the script before it runs.
param(
  [string]$Csv,
  [string]$Db = "mi",
  [switch]$AllowPending
)

$ErrorActionPreference = "Stop"
if (-not $Csv) { throw "Missing -Csv <path to vn_export_long.csv>" }
$env:PGCLIENTENCODING = "UTF8"

if (-not (Get-Command psql -ErrorAction SilentlyContinue)) {
  throw "psql not found. Add the PostgreSQL bin folder to PATH, for example C:\Program Files\PostgreSQL\17\bin"
}
$csvPath = (Resolve-Path -Path $Csv).Path
$sha = (Get-FileHash -Algorithm SHA256 -Path $csvPath).Hash.ToLower()
$size = (Get-Item -Path $csvPath).Length
$allow = if ($AllowPending) { "true" } else { "false" }

# The CSV rows go into a small SQL file after a COPY ... FROM STDIN line, because
# psql's \copy cannot take a file name from a variable. ReadAllText drops the BOM.
$lines = [IO.File]::ReadAllText($csvPath, [Text.Encoding]::UTF8) -split "`r?`n"
$rows = $lines | Select-Object -Skip 1 | Where-Object { $_ -ne "" }
$dataFile = [IO.Path]::GetTempFileName()
$utf8 = New-Object System.Text.UTF8Encoding($false)
[IO.File]::WriteAllText($dataFile, "COPY _stg FROM STDIN WITH (FORMAT csv);`n" + ($rows -join "`n") + "`n\.`n", $utf8)

$here = Join-Path $PSScriptRoot "loaders\vn_export_baseline"
try {
  Write-Host "== prepare.sql"
  & psql -X -q -v ON_ERROR_STOP=1 -d $Db -f (Join-Path $here "prepare.sql")
  if ($LASTEXITCODE -ne 0) { throw "prepare.sql failed (exit $LASTEXITCODE)" }

  Write-Host "== load ($csvPath, sha256 $($sha.Substring(0,12))...)"
  & psql -X -q -v ON_ERROR_STOP=1 -d $Db -v "sha256=$sha" -v "byte_size=$size" -v "allow_pending=$allow" `
    -f (Join-Path $here "load_1_stage.sql") -f $dataFile -f (Join-Path $here "load_2_apply.sql")
  if ($LASTEXITCODE -ne 0) { throw "The load failed (exit $LASTEXITCODE); nothing was loaded" }
} finally {
  Remove-Item -Path $dataFile -ErrorAction SilentlyContinue
}
