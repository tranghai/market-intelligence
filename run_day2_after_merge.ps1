# Chạy sau khi anh merge PR 10 và PR 11 (runner + connector World Bank, UN Comtrade).
# Chạy ở thư mục gốc repo market-intelligence. Tài khoản database lấy từ PG_HOST, PG_PORT,
# PG_USER, PG_PASSWORD trong .env (hoặc PGHOST/PGPORT/PGUSER/PGPASSWORD đã đặt trong PowerShell).
#   powershell -ExecutionPolicy Bypass -File <đường dẫn>\run_day2_after_merge.ps1
# Chạy lại nhiều lần được: bước nào đã xong thì bỏ qua.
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

Write-Host "== 1. Lấy code mới và cài package (psycopg, PyYAML, qdrant-client, minio) ==" -ForegroundColor Cyan
Run git @("checkout", "main")
Run git @("pull", "--ff-only")
Run python @("-m", "pip", "install", "-e", ".")

Write-Host "== 2. Bổ sung .env ==" -ForegroundColor Cyan
$script:db = EnvValue "MI_DB"; if (-not $script:db) { $script:db = "mi" }
$add = @()
foreach ($kv in @("MI_RAW_STORE=minio", "MI_MINIO_ENDPOINT=", "MI_LOCAL_RAW_DIR=data/raw_store")) {
    if ($null -eq (EnvValue $kv.Split("=")[0])) { $add += $kv }
}
$newPw = $null
$dsn = EnvValue "MI_INGEST_DSN"
if (-not $dsn -or $dsn -match "change-me") {
    # Mật khẩu ngẫu nhiên cho login mi_ingest_login, chỉ nằm trong .env của anh.
    $bytes = New-Object byte[] 18
    [Security.Cryptography.RNGCryptoServiceProvider]::new().GetBytes($bytes)
    $newPw = ($bytes | ForEach-Object { $_.ToString("x2") }) -join ""
    $pgHost = if ($env:PGHOST) { $env:PGHOST } else { "localhost" }
    $pgPort = if ($env:PGPORT) { $env:PGPORT } else { "5432" }
    $envText = [regex]::Replace($envText, "(?m)^\s*MI_INGEST_DSN=.*(\r?\n)?", "")
    $add += "MI_INGEST_DSN=host=$pgHost port=$pgPort dbname=$($script:db) user=mi_ingest_login password=$newPw"
}
if ($add.Count -gt 0) {
    if ($envText.Length -gt 0 -and -not $envText.EndsWith("`n")) { $envText += "`r`n" }
    $envText += "`r`n# Ingestion runner (PR 10)`r`n" + ($add -join "`r`n") + "`r`n"
    [IO.File]::WriteAllText($envPath, $envText, (New-Object Text.UTF8Encoding $false))
    Write-Host ("Đã thêm vào .env: " + (($add | ForEach-Object { $_.Split("=")[0] }) -join ", "))
} else { Write-Host ".env đã đủ." }

Write-Host "== 3. Migration 0006, 0007 và mã HS (nếu chưa có) ==" -ForegroundColor Cyan
Push-Location (Join-Path $Repo "db")
try {
    if ((Q "SELECT count(*) FROM catalog.source_datasets WHERE dataset_code = 'TRADE_NEWS'") -eq "0") {
        Run psql @("-X", "-v", "ON_ERROR_STOP=1", "-d", $script:db, "-f", "migrations/0006_w1_registry_fixes.sql")
    } else { Write-Host "0006 đã chạy." }
    if ((Q "SELECT count(*) FROM catalog.connector_configs c JOIN catalog.source_datasets d USING (dataset_id) WHERE d.dataset_code = 'UNCOMTRADE_VN_REPORTED' AND c.config ? 'partnerCode'") -eq "0") {
        Run psql @("-X", "-v", "ON_ERROR_STOP=1", "-d", $script:db, "-f", "migrations/0007_comtrade_vn_partners.sql")
    } else { Write-Host "0007 đã chạy." }
    if ([int](Q "SELECT count(*) FROM ref.classification_codes WHERE system_code = 'HS2022'") -lt 33) {
        Run psql @("-X", "-v", "ON_ERROR_STOP=1", "-d", $script:db, "-f", "seeds/load_reference_csv.sql")
    } else { Write-Host "33 mã HS đã có." }

    Write-Host "== 4. Login mi_ingest_login ==" -ForegroundColor Cyan
    if (-not $newPw -and (Q "SELECT count(*) FROM pg_roles WHERE rolname = 'mi_ingest_login'") -eq "0") {
        # .env đã có MI_INGEST_DSN nhưng login chưa được tạo: dùng mật khẩu trong DSN
        $m = [regex]::Match($dsn, "password=(\S+)")
        if ($m.Success) { $newPw = $m.Groups[1].Value }
    }
    if ($newPw) {
        if ((Q "SELECT rolsuper OR rolcreaterole FROM pg_roles WHERE rolname = current_user") -ne "t") {
            throw "$($env:PGUSER) không có quyền tạo login. Đặt PG_USER/PG_PASSWORD trong .env thành postgres (hoặc user có CREATEROLE) rồi chạy lại."
        }
        Run psql @("-X", "-v", "ON_ERROR_STOP=1", "-d", $script:db, "-v", "app_pw=", "-v", "ingest_pw=$newPw",
                   "-v", "reviewer_pw=", "-v", "readonly_pw=", "-f", "../infra/dev_logins.sql")
        # Nếu login đã có từ trước, đặt lại mật khẩu cho khớp .env
        "ALTER ROLE mi_ingest_login PASSWORD :'pw';" | & psql -X -q -v ON_ERROR_STOP=1 -d $script:db -v "pw=$newPw"
        if ($LASTEXITCODE -ne 0) { throw "Không đặt được mật khẩu mi_ingest_login" }
    } else { Write-Host "MI_INGEST_DSN đã có trong .env, giữ nguyên login." }

    Write-Host "== 5. Kiểm tra trước khi chạy ==" -ForegroundColor Cyan
    Q "SELECT 'TRADE_NEWS lag ' || release_lag_days || ', HS ' || (SELECT count(*) FROM ref.classification_codes WHERE system_code = 'HS2022') FROM catalog.source_datasets WHERE dataset_code = 'TRADE_NEWS'" | Write-Host
    Q "SELECT string_agg(dataset_code || '=' || catalog.can_fetch(dataset_id), ', ' ORDER BY dataset_code) FROM catalog.source_datasets WHERE dataset_code IN ('WB_WDI_TRADE_VN','UNCOMTRADE_PARTNER_MIRROR','UNCOMTRADE_VN_REPORTED')" | Write-Host
} finally { Pop-Location }

if (-not (EnvValue "COMTRADE_API_KEY")) {
    Write-Warning "Chưa có COMTRADE_API_KEY: Comtrade chạy bản xem trước, tối đa 500 dòng mỗi lần gọi, dễ bị dừng ở DQ."
}
$store = EnvValue "MI_RAW_STORE"
if (-not $store -or $store -eq "minio") {
    $port = EnvValue "MINIO_API_PORT"; if (-not $port) { $port = "9000" }
    if (-not (Test-NetConnection localhost -Port ([int]$port) -InformationLevel Quiet -WarningAction SilentlyContinue)) {
        throw "MinIO chưa chạy ở cổng $port. Mở Docker và chạy: docker compose up -d"
    }
}

Write-Host "== 6. Chạy 3 dataset API ==" -ForegroundColor Cyan
& python -m mi.ingest.run --dataset WB_WDI_TRADE_VN --dataset UNCOMTRADE_PARTNER_MIRROR --dataset UNCOMTRADE_VN_REPORTED
$runExit = $LASTEXITCODE

Write-Host "== 7. Kết quả trong database ==" -ForegroundColor Cyan
& psql -X -d $script:db -c "SELECT d.dataset_code, r.state, r.records_fetched, r.records_loaded, r.records_quarantined, r.error_code, r.finished_at FROM ingest.ingestion_runs r JOIN ingest.ingestion_jobs j USING (job_id) JOIN catalog.source_datasets d USING (dataset_id) ORDER BY r.started_at DESC LIMIT 3;"
& psql -X -d $script:db -c "SELECT d.dataset_code, t.period_start, g.code AS partner, c.code AS hs, round(t.trade_value_usd / 1e6, 1) AS usd_mn FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id) JOIN ref.geographies g ON g.geo_id = t.partner_geo_id JOIN ref.classification_codes c ON c.class_id = t.class_id WHERE t.is_latest AND d.dataset_code = 'UNCOMTRADE_VN_REPORTED' AND c.code IN ('TOTAL', '0901') AND g.code IN ('WLD', 'USA', 'CHN') ORDER BY 1, 2, 3, 4;"
& psql -X -d $script:db -c "SELECT d.dataset_code, count(*) AS rows_latest FROM catalog.source_datasets d JOIN obs.trade_flows t USING (dataset_id) WHERE t.is_latest AND d.dataset_code LIKE 'UNCOMTRADE%' GROUP BY 1 UNION ALL SELECT d.dataset_code, count(*) FROM catalog.source_datasets d JOIN obs.indicator_observations o USING (dataset_id) WHERE o.is_latest AND d.dataset_code = 'WB_WDI_TRADE_VN' GROUP BY 1 ORDER BY 1;"
& psql -X -d $script:db -c "SELECT d.dataset_code, q.reason_code, count(*) FROM ingest.quarantine_records q JOIN ingest.ingestion_runs r USING (run_id) JOIN ingest.ingestion_jobs j USING (job_id) JOIN catalog.source_datasets d USING (dataset_id) WHERE r.run_id IN (SELECT DISTINCT ON (j2.dataset_id) r2.run_id FROM ingest.ingestion_runs r2 JOIN ingest.ingestion_jobs j2 USING (job_id) ORDER BY j2.dataset_id, r2.started_at DESC) GROUP BY 1, 2 ORDER BY 1, 3 DESC;"

if ($runExit -ne 0) { Write-Warning "Có dataset không đạt SUCCEEDED/PARTIAL_SUCCESS. Gửi em toàn bộ output ở trên." }
else { Write-Host "Xong. Gửi em output từ bước 5 trở xuống để em xem." -ForegroundColor Green }
