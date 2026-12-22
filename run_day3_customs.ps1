# Chạy sau khi anh merge PR 13 (đọc bảng PDF của Hải quan, sửa NSO tháng 10).
# Chạy ở thư mục gốc repo market-intelligence; tài khoản database lấy từ PG_* trong .env như các script trước.
#   powershell -ExecutionPolicy Bypass -File .\run_day3_customs.ps1
# Đọc 5 file trong data\samples\day3. Chạy lại nhiều lần được.
param([string]$Repo = (Get-Location).Path)

$ErrorActionPreference = "Stop"
# Chữ tiếng Việt hiện đúng trong cửa sổ PowerShell (trước đây trích dẫn bị lỗi font)
chcp 65001 > $null
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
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

Write-Host "== 1. Lấy code mới và cài lại package (có thêm thư viện đọc PDF pdfplumber) ==" -ForegroundColor Cyan
Run git @("checkout", "main")
Run git @("pull", "--ff-only")
if (-not (Test-Path "src\mi\connectors\customs.py")) { throw "main chưa có connector Hải quan: merge PR 13 trước rồi chạy lại." }
Run python @("-m", "pip", "install", "-q", "-e", ".")

Write-Host "== 2. Migration 0009 (nếu chưa chạy) ==" -ForegroundColor Cyan
Push-Location (Join-Path $Repo "db")
try {
    if ([int](Q "SELECT count(*) FROM ref.classification_codes WHERE system_code = 'VN_CUSTOMS_GOODS'") -lt 59) {
        Run psql @("-X", "-v", "ON_ERROR_STOP=1", "-d", $script:db, "-f", "migrations/0009_customs_pdf_tables.sql")
    } else { Write-Host "0009 đã chạy." }
    Q "SELECT string_agg(dataset_code || ' được phép tải: ' || catalog.can_fetch(dataset_id), '; ') FROM catalog.source_datasets WHERE dataset_code LIKE 'VN_CUSTOMS_TRADE_%'" | Write-Host
} finally { Pop-Location }

Write-Host "== 3. Chạy lại NSO (báo cáo tháng 10 giờ phải đủ 10 số) ==" -ForegroundColor Cyan
& python -m mi.ingest.run --dataset VN_NSO_SOCIOECON_MONTHLY
$nsoExit = $LASTEXITCODE

Write-Host "== 4. Nạp 5 bảng Hải quan đã tải ==" -ForegroundColor Cyan
$dir = Join-Path $Repo "data\samples\day3"
$files = @(
  @("customs_013K_xuat_ky1_T2-2026.pdf", "https://files.customs.gov.vn/CustomsCMS/TONG_CUC/2026/2/24/2026-t2k1-1x(vn-sb).pdf"),
  @("customs_013K_xuat_ky1_T3-2026.pdf", "https://files.customs.gov.vn/CustomsCMS/TONG_CUC/2026/3/18/2026-T3K1-1X(VN-SB).pdf"),
  @("customs_015T_xuat_thang_T4-2026.pdf", "https://files.customs.gov.vn/CustomsCMS/TONG_CUC/2026/5/7/2026-t4-2x(vn-sb).pdf"),
  @("customs_020T_xuat_thitruong_T12-2023_sobo.pdf", "https://files.customs.gov.vn/CustomsCMS/TONG_CUC/2024/1/11/2023-T12-5X(VN-SB).pdf"),
  @("customs_020T_xuat_thitruong_T12-2025_chinhthuc.pdf", "https://files.customs.gov.vn/CustomsCMS/TONG_CUC/2026/5/18/2025-T12T-5X(VN-CT).pdf")
)
$runArgs = @("-m", "mi.ingest.run", "--dataset", "VN_CUSTOMS_TRADE_MONTHLY", "--dataset", "VN_CUSTOMS_TRADE_HALFMONTH")
foreach ($f in $files) {
    $p = Join-Path $dir $f[0]
    if (-not (Test-Path $p)) { throw "Thiếu file $p" }
    $runArgs += @("--file", $p, "--source-url", $f[1])
}
& python @runArgs
$cusExit = $LASTEXITCODE

Write-Host "== 5. Kết quả ==" -ForegroundColor Cyan
& psql -X -d $script:db -c "SELECT DISTINCT ON (d.dataset_code) d.dataset_code, r.state, r.records_fetched, r.records_loaded, r.records_quarantined, r.error_code FROM ingest.ingestion_runs r JOIN ingest.ingestion_jobs j USING (job_id) JOIN catalog.source_datasets d USING (dataset_id) WHERE d.dataset_code IN ('VN_NSO_SOCIOECON_MONTHLY','VN_CUSTOMS_TRADE_MONTHLY','VN_CUSTOMS_TRADE_HALFMONTH') ORDER BY d.dataset_code, r.started_at DESC;"
& psql -X -d $script:db -c "SELECT t.period_start AS ky, t.dimensions, round(t.trade_value_usd / 1e9, 2) AS xuat_khau_ty_usd FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id) WHERE d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY' AND t.is_latest AND t.flow_code = 'X' AND t.period_end = '2026-10-31' ORDER BY t.dimensions::text;"
& psql -X -d $script:db -c "SELECT t.frequency, g.code AS thi_truong, round(t.trade_value_usd / 1e9, 2) AS ty_usd, t.is_preliminary AS so_bo FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id) JOIN ref.classification_codes c USING (class_id) JOIN ref.geographies g ON g.geo_id = t.partner_geo_id WHERE d.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY' AND t.is_latest AND c.system_code = 'HS2022' AND c.code = 'TOTAL' AND t.frequency = 'Y' AND t.period_start = '2025-01-01' ORDER BY t.trade_value_usd DESC LIMIT 8;"
& psql -X -d $script:db -c "SELECT t.period_start, t.frequency, t.dimensions, t.trade_value_usd AS usd, t.net_weight_kg / 1000 AS tan, t.is_preliminary AS so_bo, left(e.quote_excerpt, 110) AS trich_dan FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id) JOIN ref.classification_codes c USING (class_id) JOIN ref.geographies g ON g.geo_id = t.partner_geo_id LEFT JOIN evidence.evidence_items e ON e.kind = 'trade_flow' AND e.target_id = t.flow_id WHERE d.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY' AND t.is_latest AND c.code = 'COFFEE' AND ((g.code = 'USA' AND t.frequency = 'Y') OR (g.code = 'WLD' AND t.period_start = '2026-01-01')) ORDER BY 1, 2;"
& psql -X -d $script:db -c "SELECT t.period_start, t.period_end, t.dimensions, t.trade_value_usd AS tong_usd FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id) JOIN ref.classification_codes c USING (class_id) WHERE d.dataset_code = 'VN_CUSTOMS_TRADE_HALFMONTH' AND t.is_latest AND c.code = 'TOTAL' ORDER BY t.period_end, t.dimensions::text;"
& psql -X -d $script:db -c "SELECT d.dataset_code, q.check_code, q.outcome, q.rows_checked, q.rows_failed FROM ingest.dq_results q JOIN ingest.ingestion_runs r USING (run_id) JOIN ingest.ingestion_jobs j USING (job_id) JOIN catalog.source_datasets d USING (dataset_id) WHERE d.dataset_code LIKE 'VN_CUSTOMS_TRADE_%' AND r.started_at > now() - interval '1 hour' AND q.check_code IN ('groups_le_total','unmapped_group') ORDER BY r.started_at DESC, 1, 2;"
& psql -X -d $script:db -c "SELECT d.dataset_code, q.reason_code, left(q.detail::text, 120) AS detail FROM ingest.quarantine_records q JOIN ingest.ingestion_runs r USING (run_id) JOIN ingest.ingestion_jobs j USING (job_id) JOIN catalog.source_datasets d USING (dataset_id) WHERE r.started_at > now() - interval '1 hour' ORDER BY r.started_at DESC LIMIT 15;"

if ($nsoExit -ne 0 -or $cusExit -ne 0) { Write-Warning "Có lần chạy không đạt SUCCEEDED/PARTIAL_SUCCESS. Gửi em toàn bộ output." }
else { Write-Host "Xong. Gửi em output từ bước 3 trở xuống." -ForegroundColor Green }
