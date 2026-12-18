<#
  Run build_db.ps1 against the PostgreSQL installed on this machine.
  Finds psql, reads PG_PORT, PG_USER and PG_PASSWORD from the repo's .env
  (defaults: 5432, mi_owner, ask for the password), then builds the database.

  Usage, from the repo root:
    powershell -ExecutionPolicy Bypass -File .\db\run_local.ps1
#>
$ErrorActionPreference = "Stop"

if (-not (Get-Command psql -ErrorAction SilentlyContinue)) {
  $bin = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue |
    Sort-Object { [int]$_.Directory.Parent.Name } -Descending |
    Select-Object -First 1
  if (-not $bin) { throw "psql.exe not found under C:\Program Files\PostgreSQL" }
  $env:Path = "$($bin.DirectoryName);$env:Path"
}

$cfg = @{ PG_PORT = "5432"; PG_USER = "mi_owner"; PG_PASSWORD = ""; MI_DB = "mi" }
$envFile = Join-Path (Split-Path $PSScriptRoot -Parent) ".env"
if (Test-Path $envFile) {
  foreach ($line in Get-Content -Path $envFile -Encoding UTF8) {
    if ($line -match '^\s*(PG_PORT|PG_USER|PG_PASSWORD|MI_DB)\s*=\s*(.*?)\s*$') {
      $value = $Matches[2].Trim('"').Trim("'")
      if ($value -ne "") { $cfg[$Matches[1]] = $value }
    }
  }
}

$env:PGHOST = "localhost"
$env:PGPORT = $cfg.PG_PORT
$env:PGUSER = $cfg.PG_USER
if ($cfg.PG_PASSWORD -ne "") {
  $env:PGPASSWORD = $cfg.PG_PASSWORD
} elseif (-not $env:PGPASSWORD) {
  $secure = Read-Host "Password for PostgreSQL user $($cfg.PG_USER)" -AsSecureString
  $env:PGPASSWORD = (New-Object System.Net.NetworkCredential("", $secure)).Password
}

Write-Host "Connecting to localhost:$($env:PGPORT) as $($env:PGUSER), database $($cfg.MI_DB)"
& (Join-Path $PSScriptRoot "build_db.ps1") -Db $cfg.MI_DB
