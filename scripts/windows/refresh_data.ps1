# Làm mới dữ liệu xuất khẩu, nhập khẩu và kiểm lại: World Bank, gateway, bảng Hải quan mới, văn bản FTA, độ phủ 2024-2026,
# UN Comtrade, golden set. Mở Docker (Qdrant, MinIO) trước:
#   powershell -ExecutionPolicy Bypass -File .\scripts\windows\refresh_data.ps1          # embed bằng CPU
#   powershell -ExecutionPolicy Bypass -File .\scripts\windows\refresh_data.ps1 -Gpu     # embed bằng card NVIDIA
# Bảng Hải quan mới tải tay (015.T, 020.T xuất khẩu; 016.T, 021.T nhập khẩu...) để trong data\customs\new\; nếu có data\customs\new\sources.txt,
# mỗi dòng dạng  tên file|link gốc  thì link đó được ghi làm nguồn. Bước nào lỗi thì vẫn chạy tiếp bước sau.
# Comtrade chỉ tải lại khi chưa có lần chạy thành công trong 20 giờ qua; thêm -RefreshComtrade để tải lại.
# Toàn bộ output được ghi vào logs\refresh_data_<ngày giờ>.txt.
param([string]$Repo, [switch]$Gpu, [switch]$RefreshComtrade)
if (-not $Repo) { $Repo = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent }
. (Join-Path $PSScriptRoot "_common.ps1")
$here = $PSScriptRoot

# Nhật ký: mọi dòng hiện trên màn hình cũng ghi vào file (UTF-8)
$logDir = Join-Path $Repo "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir ("refresh_data_" + (Get-Date -Format "yyyyMMdd_HHmm") + ".txt")
$utf8 = New-Object Text.UTF8Encoding $false
function Say([string]$text, [string]$color = "Gray") {
    Write-Host $text -ForegroundColor $color
    [IO.File]::AppendAllText($log, $text + "`r`n", $utf8)
}
# Chạy một lệnh, in và ghi từng dòng output; trả về mã thoát. Dòng ghi ra stderr không làm dừng script.
function Exec([string]$exe, [string[]]$argv) {
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    try {
        & $exe @argv 2>&1 | ForEach-Object { $t = "$_"; if ($t -ne "System.Management.Automation.RemoteException") { Say $t } }
        return $LASTEXITCODE
    } finally { $ErrorActionPreference = $old }
}
function Q([string]$sql) {   # như Q trong _common.ps1 nhưng trả về "" nếu lỗi, để các bước sau vẫn chạy
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    # SQL qua file UTF-8: Windows PowerShell đổi tham số dòng lệnh sang bảng mã ANSI, nên chữ có dấu trong -c tới psql bị hỏng
    $tmp = [IO.Path]::GetTempFileName()
    [IO.File]::WriteAllText($tmp, $sql, $utf8)
    try { $out = & psql -X -A -t -d $db -f $tmp 2>$null; return ("$out").Trim() }
    finally { $ErrorActionPreference = $old; Remove-Item $tmp -ErrorAction SilentlyContinue }
}
$ps = (Get-Process -Id $PID).Path
$results = New-Object System.Collections.Generic.List[object]
function Note([string]$step, [string]$state, [string]$detail) {
    $results.Add([pscustomobject]@{ Buoc = $step; KetQua = $state; GhiChu = $detail })
}
function Child([string]$file, [string[]]$extra) {
    $argv = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", (Join-Path $here $file), "-Repo", $Repo)
    if ($extra) { $argv += $extra }
    return (Exec $ps $argv)
}
function LastRun([string]$dataset) {   # lần chạy mới nhất của một dataset trong 3 giờ qua
    $r = Q "SELECT r.state || ' (lấy ' || coalesce(r.records_fetched, 0) || ', nạp ' || coalesce(r.records_loaded, 0) || ', cách ly ' || coalesce(r.records_quarantined, 0) || ')' FROM ingest.ingestion_runs r JOIN ingest.ingestion_jobs j USING (job_id) JOIN catalog.source_datasets d USING (dataset_id) WHERE d.dataset_code = '$dataset' AND r.started_at > now() - interval '3 hours' ORDER BY r.started_at DESC LIMIT 1"
    if ($r) { return $r } else { return "không có lần chạy mới" }
}

Say "== 0. Kiểm tra trước khi chạy ($(Get-Date -Format 'dd/MM/yyyy HH:mm')) ==" "Cyan"
$dirty = (& git status --porcelain --untracked-files=no) -join "`n"
if ($dirty) { Say "Repo có file đã sửa, git pull có thể dừng:`n$dirty" "Yellow" }
if ((Q "SELECT 1") -ne "1") { throw "Không kết nối được database $db bằng $($env:PGUSER). Kiểm tra PostgreSQL đang chạy." }
Say "Database ${db}: kết nối được bằng $($env:PGUSER)."
$null = StartServices -Qdrant
$qdrantUp = $false
try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 -Uri "$qUrl/collections" | Out-Null; $qdrantUp = $true } catch { }
Say ("Qdrant ($qUrl): " + $(if ($qdrantUp) { "đang chạy" } else { "KHÔNG chạy, mở Docker Desktop rồi docker compose up -d qdrant" }))
$docDir = Join-Path $Repo "data\docs\fta"
$docs = @(Get-ChildItem $docDir -File -ErrorAction SilentlyContinue | Where-Object { $_.Extension -in ".pdf", ".docx", ".html", ".htm", ".txt", ".md" })
Say "Văn bản FTA trong data\docs\fta: $($docs.Count) file$(if ($docs) { ': ' + (($docs | ForEach-Object Name) -join ', ') })"
# Bảng số liệu Hải quan/NSO không phải thông tư: nạp vào kho văn bản sẽ lẫn vào kết quả tìm quy tắc xuất xứ
$notFta = @($docs | Where-Object { $_.Name -match '^(customs|nso)_' })
if ($notFta) {
    Say ("Trong data\docs\fta có $($notFta.Count) file số liệu Hải quan/NSO, không phải thông tư, bước 4 bỏ qua: " + (($notFta | ForEach-Object Name) -join ', ') + ". Chuyển chúng sang data\customs\new.") "Yellow"
    $docs = @($docs | Where-Object { $_.Name -notmatch '^(customs|nso)_' })
}
$cusDir = Join-Path $Repo "data\customs\new"
$cusFiles = @(Get-ChildItem $cusDir -Filter *.pdf -File -ErrorAction SilentlyContinue)
Say "Bảng Hải quan mới trong data\customs\new: $($cusFiles.Count) file$(if ($cusFiles) { ': ' + (($cusFiles | ForEach-Object Name) -join ', ') })"

Say "`n== 1. World Bank: 7 chỉ số (load_world_bank.ps1) ==" "Cyan"
$code = Child "load_world_bank.ps1" @()
Note "1. World Bank" $(if ($code -eq 0) { "OK" } else { "LỖI" }) (LastRun "WB_WDI_TRADE_VN")

Say "`n== 2. Retrieval Gateway và golden set xuất khẩu (setup_gateway.ps1) ==" "Cyan"
$code = Child "setup_gateway.ps1" @()
$envText = [IO.File]::ReadAllText($envPath)          # bước 2 có thể vừa thêm MI_GATEWAY_DSN
$calls = Q "SELECT count(*) FROM ops.audit_events WHERE actor = 'agent:gateway' AND created_at > now() - interval '1 hour'"
Note "2. Gateway" $(if ($code -eq 0) { "OK" } else { "LỖI" }) "$calls lần gọi tool trong 1 giờ qua; MI_GATEWAY_DSN $(if (EnvValue 'MI_GATEWAY_DSN') { 'có' } else { 'CHƯA có' })"

Say "`n== 3. Bảng Hải quan mới trong data\customs\new ==" "Cyan"
if ($cusFiles) {
    $urls = @{}
    $srcFile = Join-Path $cusDir "sources.txt"
    if (Test-Path $srcFile) {
        foreach ($line in [IO.File]::ReadAllLines($srcFile)) {
            $parts = ($line.Trim() -replace "^[-*]\s+", "").Split("|", 2)
            if ($parts.Count -eq 2 -and $parts[0].Trim()) { $urls[$parts[0].Trim()] = $parts[1].Trim() }
        }
    }
    $argv = @("-m", "mi.ingest.run", "--dataset", "VN_CUSTOMS_TRADE_MONTHLY", "--dataset", "VN_CUSTOMS_TRADE_HALFMONTH")
    $withUrl = @($cusFiles | Where-Object { $urls.ContainsKey($_.Name) }).Count -eq $cusFiles.Count
    foreach ($f in $cusFiles) {
        $argv += @("--file", $f.FullName)
        $argv += @("--source-url", $(if ($urls[$f.Name]) { $urls[$f.Name] } else { "file:" + $f.Name }))
    }
    if (-not $withUrl) { Say ("Chưa có link trong sources.txt, ngày công bố lấy theo ngày in trên bảng: " + (($cusFiles | Where-Object { -not $urls.ContainsKey($_.Name) } | ForEach-Object Name) -join ", ")) "Yellow" }
    $code = Exec "python" $argv
    Exec "psql" @("-X", "-d", $db, "-c", "SELECT d.dataset_code, q.check_code, q.outcome, q.rows_failed FROM ingest.dq_results q JOIN ingest.ingestion_runs r USING (run_id) JOIN ingest.ingestion_jobs j USING (job_id) JOIN catalog.source_datasets d USING (dataset_id) WHERE d.dataset_code LIKE 'VN_CUSTOMS_TRADE_%' AND r.started_at > now() - interval '1 hour' AND q.outcome <> 'pass' ORDER BY 1, 2;") | Out-Null
    Note "3. Hải quan mới" $(if ($code -eq 0) { "OK" } else { "LỖI" }) ("tháng: " + (LastRun "VN_CUSTOMS_TRADE_MONTHLY") + "; nửa tháng: " + (LastRun "VN_CUSTOMS_TRADE_HALFMONTH"))
} else {
    Say "Chưa có file, bỏ qua."
    Note "3. Hải quan mới" "BỎ QUA" "chưa có file trong data\customs\new"
}

$ftaOk = $false
Say "`n== 4. Văn bản FTA: nạp, embed, golden set FTA (load_fta_documents.ps1) ==" "Cyan"
if (-not $docs) {
    Say "Chưa có văn bản trong data\docs\fta, bỏ qua." "Yellow"
    Note "4. Văn bản FTA" "BỎ QUA" "chưa có văn bản trong data\docs\fta"
} elseif (-not $qdrantUp) {
    Say "Qdrant không chạy, bỏ qua bước này." "Yellow"
    Note "4. Văn bản FTA" "BỎ QUA" "Qdrant không chạy"
} else {
    $code = if ($Gpu) { Child "load_fta_documents.ps1" @("-Gpu") } else { Child "load_fta_documents.ps1" @() }
    $chunks = Q "SELECT count(DISTINCT d.document_id) || ' văn bản, ' || count(c.chunk_id) || ' đoạn, ' || count(c.indexed_at) || ' đã embed' FROM doc.documents d JOIN doc.document_versions v ON v.document_id = d.document_id AND v.is_current LEFT JOIN doc.document_chunks c ON c.version_id = v.version_id JOIN catalog.source_datasets s ON s.dataset_id = d.dataset_id WHERE s.dataset_code = 'VN_LEGAL_FTA_TEXTS'"
    $noText = Q "SELECT count(DISTINCT q.detail->>'file') FROM ingest.quarantine_records q JOIN ingest.ingestion_runs r USING (run_id) JOIN ingest.ingestion_jobs j USING (job_id) JOIN catalog.source_datasets d USING (dataset_id) WHERE d.dataset_code = 'VN_LEGAL_FTA_TEXTS' AND r.run_id = (SELECT r2.run_id FROM ingest.ingestion_runs r2 JOIN ingest.ingestion_jobs j2 USING (job_id) WHERE j2.dataset_id = d.dataset_id ORDER BY r2.started_at DESC LIMIT 1) AND q.reason_code = 'no_text'"
    if (-not $noText) { $noText = "0" }
    $state = if ($code -ne 0) { "LỖI" } elseif ([int]$noText -gt 0) { "CHƯA ĐỦ" } else { "OK" }
    $ftaOk = ($code -eq 0) -and $chunks -and -not $chunks.StartsWith("0 ")
    Note "4. Văn bản FTA" $state "$chunks; $noText file không có chữ (bản scan)"
}

Say "`n== 5. Độ phủ dữ liệu xuất khẩu và nhập khẩu 2024-2026 ==" "Cyan"
$m13 = Join-Path $Repo "db\migrations\0013_customs_group_hs.sql"
if ((Test-Path $m13) -and (Q "SELECT to_regclass('ref.customs_group_hs') IS NULL") -eq "t") {
    Say "Chạy migration 0013 (nhóm hàng Hải quan với mã HS)"
    Push-Location (Join-Path $Repo "db")
    try { $c13 = Exec "psql" @("-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", $db, "-f", "migrations/0013_customs_group_hs.sql") }
    finally { Pop-Location }
    if ($c13 -ne 0) { Say "Migration 0013 lỗi, xem phía trên." "Red" }
}
$code = Exec "psql" @("-X", "-d", $db, "-f", (Join-Path $Repo "db\checks\trade_coverage.sql"))
$gaps = @()
foreach ($side in @(@("X", "xuất", "015.T", "020.T"), @("M", "nhập", "016.T", "021.T"))) {
    $cus = "FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id) JOIN ref.geographies g ON g.geo_id = t.partner_geo_id WHERE d.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY' AND t.is_latest AND t.flow_code = '$($side[0])'"
    foreach ($y in @(2024, 2025)) {
        if ((Q "SELECT count(*) $cus AND t.frequency = 'Y' AND t.period_start = '$y-01-01' AND g.code <> 'WLD' AND NOT t.is_preliminary") -eq "0") { $gaps += "$($side[1]): $($side[3]) 12/$y chính thức" }
        if ((Q "SELECT count(*) $cus AND t.frequency = 'Y' AND t.period_start = '$y-01-01' AND t.dimensions ? 'ownership'") -eq "0") { $gaps += "$($side[1]): $($side[2]) 12/$y (cả năm, khu vực FDI)" }
    }
    if ((Q "SELECT count(*) $cus AND t.frequency = 'M' AND t.period_start >= '2026-05-01' AND g.code = 'WLD'") -eq "0") { $gaps += "$($side[1]): $($side[2]) mới nhất của 2026 (sau tháng 4)" }
}
Note "5. Độ phủ 2024-2026" $(if ($code -ne 0) { "LỖI" } elseif ($gaps) { "CÒN THIẾU" } else { "OK" }) $(if ($gaps) { "thiếu " + ($gaps -join "; ") + ". Chạy load_customs.ps1 để tải" } else { "đủ các bảng Hải quan chính" })

Say "`n== 6. UN Comtrade theo mã HS mới của nhóm hàng Hải quan ==" "Cyan"
if ((Q "SELECT to_regclass('obs.v_comtrade_by_customs_group') IS NOT NULL") -ne "t") {
    Note "6. Comtrade mã HS mới" "BỎ QUA" "chưa chạy migration 0013"
} elseif (-not $RefreshComtrade -and (Q "SELECT count(DISTINCT d.dataset_code) FROM ingest.ingestion_runs r JOIN ingest.ingestion_jobs j USING (job_id) JOIN catalog.source_datasets d USING (dataset_id) WHERE d.dataset_code IN ('UNCOMTRADE_PARTNER_MIRROR', 'UNCOMTRADE_VN_REPORTED') AND r.state = 'SUCCEEDED' AND r.started_at > now() - interval '20 hours'") -eq "2") {
    Note "6. Comtrade mã HS mới" "BỎ QUA" "đã tải thành công trong 20 giờ qua (thêm -RefreshComtrade để tải lại)"
} elseif (-not (EnvValue "COMTRADE_API_KEY")) {
    Note "6. Comtrade mã HS mới" "BỎ QUA" "chưa có COMTRADE_API_KEY trong .env (bản xem trước chỉ trả 500 dòng)"
} else {
    $code = Child "load_comtrade.ps1" @()
    Note "6. Comtrade mã HS mới" $(if ($code -eq 0) { "OK" } else { "LỖI" }) ("đối ứng: " + (LastRun "UNCOMTRADE_PARTNER_MIRROR") + "; VN báo cáo: " + (LastRun "UNCOMTRADE_VN_REPORTED"))
}

Say "`n== 7. Golden set: số xuất khẩu, nhập khẩu và văn bản FTA ==" "Cyan"
if (-not (EnvValue "MI_GATEWAY_DSN")) {
    Note "7. Golden set" "BỎ QUA" "chưa có MI_GATEWAY_DSN (bước 2 lỗi)"
} else {
    $argv = @("-m", "mi.eval.golden_check", "--file", "evals/golden/export_w1.yaml", "--file", "evals/golden/import_w1.yaml", "--file", "evals/golden/fta_w1.yaml")
    if ($ftaOk) { $argv += "--retrieval" }
    else { Say "Văn bản FTA chưa nạp được ở bước 4, nên chưa kiểm phần tìm văn bản (các câu FTA hiện SKIPPED)." "Yellow" }
    $out = New-Object System.Collections.Generic.List[string]
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    try { & python @argv 2>&1 | ForEach-Object { $s = "$_"; $out.Add($s); Say $s }; $code = $LASTEXITCODE }
    finally { $ErrorActionPreference = $old }
    # dòng tổng kết của golden_check, dạng "DIFF 1, NOT_LOADED 12, PASS 30"
    $summary = $out | Where-Object { $_ -match '^[A-Z_]+ \d+(, [A-Z_]+ \d+)*$' } | Select-Object -Last 1
    if (-not $summary) { $summary = "không đọc được kết quả, xem nhật ký" }
    Note "7. Golden set" $(if ($code -eq 0) { "OK" } else { "CÓ CÂU CHƯA ĐẠT" }) $summary
}

Say "`n== Tóm tắt ==" "Green"
foreach ($r in $results) {
    $color = switch ($r.KetQua) { "OK" { "Green" } "BỎ QUA" { "Yellow" } default { "Red" } }
    Say ("{0,-22} {1,-16} {2}" -f $r.Buoc, $r.KetQua, $r.GhiChu) $color
}
Say "`nNhật ký đầy đủ: $log" "Green"
