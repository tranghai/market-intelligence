# Chạy sau khi anh merge PR 12 (connector báo cáo tháng của NSO).
# Chạy ở thư mục gốc repo market-intelligence; tài khoản database lấy từ PG_* trong .env như script ngày 2.
#   powershell -ExecutionPolicy Bypass -File .\run_day3_nso.ps1
# Chạy lại nhiều lần được.
param([string]$Repo = (Get-Location).Path)

$ErrorActionPreference = "Stop"
Set-Location $Repo
$env:PGCLIENTENCODING = "UTF8"
if (-not (Test-Path ".env")) { throw "Không thấy .env ở $Repo" }

$envPath = Join-Path $Repo ".env"
$envText = [IO.File]::ReadAllText($envPath)
function EnvValue([string]$name) {
    $m = [regex]::Match($envText, "(?m)^\s*$name=(.*?)\s*$")
    if ($m.Success) { return $m.Groups[1].Value.Trim('"', "'") } else { return $null }
}
# Tài khoản quản trị database: lấy PG_HOST, PG_PORT, PG_USER, PG_PASSWORD trong .env
# nếu cửa sổ PowerShell chưa đặt PGHOST/PGPORT/PGUSER/PGPASSWORD.
foreach ($pair in @(@("PGHOST", "PG_HOST"), @("PGPORT", "PG_PORT"), @("PGUSER", "PG_USER"), @("PGPASSWORD", "PG_PASSWORD"))) {
    $cur = [Environment]::GetEnvironmentVariable($pair[0])
    $val = EnvValue $pair[1]
    if (-not $cur -and $val) { [Environment]::SetEnvironmentVariable($pair[0], $val) }
}
if (-not $env:PGHOST) { $env:PGHOST = "localhost" }
if (-not $env:PGUSER -or -not $env:PGPASSWORD) { throw "Thiếu PG_USER/PG_PASSWORD trong .env (hoặc PGUSER/PGPASSWORD trong PowerShell)." }
Write-Host "Kết nối database bằng $($env:PGUSER)@$($env:PGHOST):$(if ($env:PGPORT) { $env:PGPORT } else { '5432' })"

# psql: dùng PG_BIN trong .env nếu có, nếu không tìm trong C:\Program Files\PostgreSQL\<bản mới nhất>\bin
if (-not (Get-Command psql -ErrorAction SilentlyContinue)) {
    $bin = EnvValue "PG_BIN"
    if (-not $bin) {
        $bin = Get-ChildItem "$env:ProgramFiles\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue |
            Sort-Object { [int]($_.Directory.Parent.Name -replace '\D', '') } -Descending |
            Select-Object -First 1 | ForEach-Object { $_.DirectoryName }
    }
    if (-not $bin -or -not (Test-Path (Join-Path $bin "psql.exe"))) {
        throw "Không tìm thấy psql.exe. Thêm dòng PG_BIN=C:\Program Files\PostgreSQL\17\bin vào .env rồi chạy lại."
    }
    $env:Path = "$bin;$env:Path"
}
Write-Host "psql: $((Get-Command psql).Source)"

function Run([string]$exe, [string[]]$argv) {
    & $exe @argv
    if ($LASTEXITCODE -ne 0) { throw "$exe $($argv -join ' ') lỗi (mã $LASTEXITCODE)" }
}
function Q([string]$sql) {   # một giá trị từ database mi
    # SQL qua file UTF-8: Windows PowerShell đổi tham số dòng lệnh sang bảng mã ANSI, nên chữ có dấu trong -c tới psql bị hỏng
    $tmp = [IO.Path]::GetTempFileName()
    [IO.File]::WriteAllText($tmp, $sql, (New-Object Text.UTF8Encoding $false))
    try { $out = & psql -X -A -t -v ON_ERROR_STOP=1 -d $script:db -f $tmp } finally { Remove-Item $tmp -ErrorAction SilentlyContinue }
    if ($LASTEXITCODE -ne 0) { throw "psql lỗi: $sql" }
    return ("$out").Trim()
}

$script:db = EnvValue "MI_DB"; if (-not $script:db) { $script:db = "mi" }
if (-not (EnvValue "MI_INGEST_DSN")) { throw "Chưa có MI_INGEST_DSN trong .env: chạy run_day2_after_merge.ps1 trước." }

Write-Host "== 1. Lấy code mới và cài lại package ==" -ForegroundColor Cyan
Run git @("checkout", "main")
Run git @("pull", "--ff-only")
Run python @("-m", "pip", "install", "-q", "-e", ".")

Write-Host "== 2. Migration 0008 (nếu chưa chạy) ==" -ForegroundColor Cyan
Push-Location (Join-Path $Repo "db")
try {
    if ((Q "SELECT count(*) FROM catalog.connector_configs c JOIN catalog.source_datasets d USING (dataset_id) WHERE d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY' AND c.config ? 'listing_url'") -eq "0") {
        Run psql @("-X", "-v", "ON_ERROR_STOP=1", "-d", $script:db, "-f", "migrations/0008_nso_monthly_report.sql")
    } else { Write-Host "0008 đã chạy." }
    Q "SELECT 'VN_NSO_SOCIOECON_MONTHLY được phép tải: ' || catalog.can_fetch(dataset_id) FROM catalog.source_datasets WHERE dataset_code = 'VN_NSO_SOCIOECON_MONTHLY'" | Write-Host
} finally { Pop-Location }

Write-Host "== 3. Chạy connector NSO (2 báo cáo mới nhất) ==" -ForegroundColor Cyan
& python -m mi.ingest.run --dataset VN_NSO_SOCIOECON_MONTHLY
$runExit = $LASTEXITCODE

Write-Host "== 4. Kết quả trong database ==" -ForegroundColor Cyan
& psql -X -d $script:db -c "SELECT r.state, r.records_fetched, r.records_loaded, r.records_quarantined, r.error_code, r.finished_at FROM ingest.ingestion_runs r JOIN ingest.ingestion_jobs j USING (job_id) JOIN catalog.source_datasets d USING (dataset_id) WHERE d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY' ORDER BY r.started_at DESC LIMIT 1;"
& psql -X -d $script:db -c "SELECT t.flow_code AS flow, g.code AS partner, t.period_start, t.period_end, t.dimensions, round(t.trade_value_usd / 1e9, 2) AS ty_usd FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id) JOIN ref.geographies g ON g.geo_id = t.partner_geo_id WHERE d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY' AND t.is_latest ORDER BY t.period_end DESC, t.flow_code DESC, t.period_start DESC, partner, t.dimensions::text;"
& psql -X -d $script:db -c "SELECT r.reference_period, r.release_date, count(e.evidence_id) AS quotes, left(min(e.quote_excerpt), 90) AS sample_quote FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id) JOIN obs.dataset_releases r ON r.release_id = t.release_id LEFT JOIN evidence.evidence_items e ON e.kind = 'trade_flow' AND e.target_id = t.flow_id WHERE d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY' AND t.is_latest GROUP BY 1, 2 ORDER BY 1 DESC;"
& psql -X -d $script:db -c "SELECT q.reason_code, q.detail FROM ingest.quarantine_records q WHERE q.run_id = (SELECT r.run_id FROM ingest.ingestion_runs r JOIN ingest.ingestion_jobs j USING (job_id) JOIN catalog.source_datasets d USING (dataset_id) WHERE d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY' ORDER BY r.started_at DESC LIMIT 1);"

if ($runExit -ne 0) { Write-Warning "Lần chạy không đạt SUCCEEDED/PARTIAL_SUCCESS. Gửi em toàn bộ output." }
else { Write-Host "Xong. Gửi em output từ bước 3 trở xuống." -ForegroundColor Green }
