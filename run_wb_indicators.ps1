# Chạy sau khi anh merge PR 17 (thêm 5 chỉ số World Bank, migration 0011).
# Chạy ở thư mục gốc repo market-intelligence:
#   powershell -ExecutionPolicy Bypass -File <đường dẫn>\run_wb_indicators.ps1
# Chạy lại nhiều lần được: bước nào đã xong thì bỏ qua.
param([string]$Repo = (Get-Location).Path)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$env:PGCLIENTENCODING = "UTF8"
Set-Location $Repo
$envPath = Join-Path $Repo ".env"
if (-not (Test-Path $envPath)) { throw "Không thấy .env ở $Repo" }
$envText = [IO.File]::ReadAllText($envPath)
function EnvValue([string]$name) {
    $m = [regex]::Match($envText, "(?m)^\s*$name=(.*?)\s*$")
    if ($m.Success) { return $m.Groups[1].Value.Trim('"', "'") } else { return $null }
}
foreach ($pair in @(@("PGHOST", "PG_HOST"), @("PGPORT", "PG_PORT"), @("PGUSER", "PG_USER"), @("PGPASSWORD", "PG_PASSWORD"))) {
    $cur = [Environment]::GetEnvironmentVariable($pair[0]); $val = EnvValue $pair[1]
    if (-not $cur -and $val) { [Environment]::SetEnvironmentVariable($pair[0], $val) }
}
if (-not $env:PGHOST) { $env:PGHOST = "localhost" }
if (-not $env:PGUSER -or -not $env:PGPASSWORD) { throw "Thiếu PG_USER/PG_PASSWORD trong .env." }
if (-not (Get-Command psql -ErrorAction SilentlyContinue)) {
    $bin = EnvValue "PG_BIN"
    if (-not $bin) {
        $bin = Get-ChildItem "$env:ProgramFiles\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue |
            Sort-Object { [int]($_.Directory.Parent.Name -replace '\D', '') } -Descending |
            Select-Object -First 1 | ForEach-Object { $_.DirectoryName }
    }
    if (-not $bin -or -not (Test-Path (Join-Path $bin "psql.exe"))) { throw "Không tìm thấy psql.exe. Thêm PG_BIN=... vào .env." }
    $env:Path = "$bin;$env:Path"
}
function Run([string]$exe, [string[]]$argv) {
    & $exe @argv
    if ($LASTEXITCODE -ne 0) { throw "$exe $($argv -join ' ') lỗi (mã $LASTEXITCODE)" }
}
$db = EnvValue "MI_DB"; if (-not $db) { $db = "mi" }
function Q([string]$sql) {
    # SQL qua file UTF-8: Windows PowerShell đổi tham số dòng lệnh sang bảng mã ANSI, nên chữ có dấu trong -c tới psql bị hỏng
    $tmp = [IO.Path]::GetTempFileName()
    [IO.File]::WriteAllText($tmp, $sql, (New-Object Text.UTF8Encoding $false))
    try { $out = & psql -X -A -t -v ON_ERROR_STOP=1 -d $db -f $tmp } finally { Remove-Item $tmp -ErrorAction SilentlyContinue }
    if ($LASTEXITCODE -ne 0) { throw "psql lỗi: $sql" }
    return ("$out").Trim()
}

Write-Host "== 1. Lấy code mới ==" -ForegroundColor Cyan
Run git @("checkout", "main")
Run git @("pull", "--ff-only")
Run python @("-m", "pip", "install", "-e", ".")

Write-Host "== 2. Migration 0011 (nếu chưa chạy) ==" -ForegroundColor Cyan
if ((Q "SELECT count(*) FROM ref.indicators WHERE indicator_code = 'GDP_VALUE_WDI'") -eq "0") {
    Push-Location (Join-Path $Repo "db")
    try { Run psql @("-X", "-v", "ON_ERROR_STOP=1", "-d", $db, "-f", "migrations/0011_wb_macro_indicators.sql") }
    finally { Pop-Location }
} else { Write-Host "0011 đã chạy." }

Write-Host "== 3. Tải lại World Bank (7 chỉ số) ==" -ForegroundColor Cyan
& python -m mi.ingest.run --dataset WB_WDI_TRADE_VN
$runExit = $LASTEXITCODE

Write-Host "== 4. Số trong database, 2022-2026 ==" -ForegroundColor Cyan
& psql -X -d $db -c "SELECT i.indicator_code, i.external_codes->>'WB' AS wb_code, extract(year FROM o.period_start)::int AS nam, CASE WHEN i.default_unit_code = 'PCT' THEN round(o.value, 2)::text || ' %' ELSE round(o.value / 1e9, 2)::text || ' ty USD' END AS gia_tri FROM obs.indicator_observations o JOIN ref.indicators i USING (indicator_id) JOIN catalog.source_datasets d USING (dataset_id) WHERE d.dataset_code = 'WB_WDI_TRADE_VN' AND o.is_latest AND o.period_start >= '2022-01-01' ORDER BY 1, 3;"
& psql -X -d $db -c "SELECT r.state, r.records_fetched, r.records_loaded, r.records_quarantined, r.error_code, r.finished_at FROM ingest.ingestion_runs r JOIN ingest.ingestion_jobs j USING (job_id) JOIN catalog.source_datasets d USING (dataset_id) WHERE d.dataset_code = 'WB_WDI_TRADE_VN' ORDER BY r.started_at DESC LIMIT 1;"
if ($runExit -ne 0) { Write-Warning "Lần chạy World Bank không thành công, gửi em phần in ở trên." }
