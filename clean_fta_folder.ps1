# Dọn thư mục data\docs\fta: chuyển các bảng số liệu Hải quan/NSO để nhầm ra ngoài, gỡ chúng khỏi kho
# văn bản (database và Qdrant), rồi kiểm từng PDF còn lại xem có chữ hay là bản scan.
# Số liệu Hải quan/NSO đã nạp vào bảng số (VN_CUSTOMS_*, VN_NSO_*) không bị đụng tới; chỉ bản sao trong
# kho văn bản FTA (VN_LEGAL_FTA_TEXTS) bị gỡ. File gốc được chuyển sang data\docs\_khong_phai_fta, không xóa.
# Mở Docker (Qdrant) trước, rồi ở thư mục gốc repo:
#   powershell -ExecutionPolicy Bypass -File <đường dẫn>\clean_fta_folder.ps1
# Chạy lại nhiều lần cũng được. Toàn bộ output ghi vào logs\clean_fta_<ngày giờ>.txt: gửi em file đó.
# Draft by Claude, 2026-12-22.
param([string]$Repo = (Get-Location).Path)

$ErrorActionPreference = "Stop"
chcp 65001 > $null
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$env:PGCLIENTENCODING = "UTF8"
Set-Location $Repo
$envPath = Join-Path $Repo ".env"
if (-not (Test-Path $envPath)) { throw "Không thấy .env ở $Repo. Chạy script ở thư mục gốc repo market-intelligence." }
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
$db = EnvValue "MI_DB"; if (-not $db) { $db = "mi" }

$logDir = Join-Path $Repo "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir ("clean_fta_" + (Get-Date -Format "yyyyMMdd_HHmm") + ".txt")
$utf8 = New-Object Text.UTF8Encoding $false
function Say([string]$text, [string]$color = "Gray") {
    Write-Host $text -ForegroundColor $color
    [IO.File]::AppendAllText($log, $text + "`r`n", $utf8)
}
function Exec([string]$exe, [string[]]$argv) {
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    try {
        & $exe @argv 2>&1 | ForEach-Object { Say ("$_") }
        return $LASTEXITCODE
    } finally { $ErrorActionPreference = $old }
}
# SQL qua file UTF-8: Windows PowerShell đổi tham số dòng lệnh sang bảng mã ANSI, làm hỏng chữ có dấu
function SqlFile([string]$sql) {
    $tmp = [IO.Path]::GetTempFileName()
    [IO.File]::WriteAllText($tmp, $sql, $utf8)
    try { return (Exec "psql" @("-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", $db, "-f", $tmp)) }
    finally { Remove-Item $tmp -ErrorAction SilentlyContinue }
}
function Q([string]$sql) {
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    $tmp = [IO.Path]::GetTempFileName()
    [IO.File]::WriteAllText($tmp, $sql, $utf8)
    try { $out = & psql -X -A -t -d $db -f $tmp 2>$null; return ("$out").Trim() }
    finally { $ErrorActionPreference = $old; Remove-Item $tmp -ErrorAction SilentlyContinue }
}
$summary = New-Object System.Collections.Generic.List[string]

Say "== 0. Kiểm tra trước khi chạy ($(Get-Date -Format 'dd/MM/yyyy HH:mm')) ==" "Cyan"
if ((Q "SELECT 1") -ne "1") { throw "Không kết nối được database $db bằng $($env:PGUSER). Kiểm tra PostgreSQL đang chạy." }
Say "Database ${db}: kết nối được bằng $($env:PGUSER)."
$qPort = EnvValue "QDRANT_HTTP_PORT"; if (-not $qPort) { $qPort = "6333" }
$qUrl = "http://localhost:$qPort"
$env:MI_QDRANT_URL = $qUrl
$collection = $null
try {
    $aliases = (Invoke-RestMethod -TimeoutSec 5 -Uri "$qUrl/aliases").result.aliases
    $collection = ($aliases | Where-Object { $_.alias_name -eq "mi_chunks" } | Select-Object -First 1).collection_name
    Say ("Qdrant ($qUrl): đang chạy; alias mi_chunks -> " + $(if ($collection) { $collection } else { "CHƯA có" }))
} catch {
    Say "Qdrant ($qUrl) KHÔNG chạy. Mở Docker Desktop, docker compose up -d qdrant, rồi chạy lại." "Red"
    exit 1
}
function QdrantFtaPoints {
    if (-not $collection) { return "?" }
    $body = '{"exact": true, "filter": {"must": [{"key": "dataset_code", "match": {"value": "VN_LEGAL_FTA_TEXTS"}}]}}'
    try { return (Invoke-RestMethod -Method Post -TimeoutSec 30 -Uri "$qUrl/collections/$collection/points/count" -ContentType "application/json" -Body $body).result.count }
    catch { return "? ($($_.Exception.Message))" }
}
$pointsBefore = QdrantFtaPoints
Say "Điểm của kho văn bản FTA trên Qdrant: $pointsBefore"

Say "`n== 1. Chuyển bảng số liệu Hải quan/NSO ra khỏi data\docs\fta ==" "Cyan"
$ftaDir = Join-Path $Repo "data\docs\fta"
$outDir = Join-Path $Repo "data\docs\_khong_phai_fta"
$all = @(Get-ChildItem $ftaDir -File -ErrorAction SilentlyContinue)
$wrong = @($all | Where-Object { $_.Name -match '^(customs|nso)_' })
if ($wrong) {
    New-Item -ItemType Directory -Force -Path $outDir | Out-Null
    foreach ($f in $wrong) {
        Move-Item -Force -LiteralPath $f.FullName -Destination (Join-Path $outDir $f.Name)
        Say "  chuyển $($f.Name) -> data\docs\_khong_phai_fta"
    }
    $summary.Add("1. Chuyển file sai chỗ: $($wrong.Count) file sang data\docs\_khong_phai_fta")
} else {
    Say "Không có file Hải quan/NSO nào trong data\docs\fta."
    $summary.Add("1. Chuyển file sai chỗ: không có")
}
$left = @(Get-ChildItem $ftaDir -File -ErrorAction SilentlyContinue)
Say ("Còn lại trong data\docs\fta: " + $(if ($left) { ($left | ForEach-Object Name) -join ', ' } else { "không có file nào" }))

Say "`n== 2. Kiểm chữ trong từng PDF còn lại (pdfplumber, giống bước nạp) ==" "Cyan"
$py = @'
import sys, pathlib
import pdfplumber
d = pathlib.Path(sys.argv[1])
pdfs = sorted(p for p in d.iterdir() if p.is_file() and p.suffix.lower() == ".pdf") if d.exists() else []
if not pdfs:
    print("Không còn file PDF nào.")
scans = 0
for p in pdfs:
    try:
        with pdfplumber.open(p) as pdf:
            pages = len(pdf.pages)
            chars = sum(len((pg.extract_text() or "").strip()) for pg in pdf.pages)
            images = sum(len(pg.images) for pg in pdf.pages)
    except Exception as e:
        print(f"{p.name}: không mở được ({type(e).__name__}: {e})")
        continue
    scan = chars < 20 * max(pages, 1)
    scans += scan
    kind = "BẢN SCAN: không có chữ, cần bản .html/.docx/.txt" if scan else "có chữ, nạp được"
    print(f"{p.name}: {pages} trang, {chars} ký tự chữ, {images} ảnh -> {kind}")
print(f"SCANS={scans}")
'@
$pyFile = Join-Path ([IO.Path]::GetTempPath()) "mi_check_pdf_text.py"
[IO.File]::WriteAllText($pyFile, $py, $utf8)
$scanLine = ""
$old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
try {
    & python $pyFile $ftaDir 2>&1 | ForEach-Object {
        $s = "$_"
        if ($s -match '^SCANS=(\d+)') { $scanLine = $Matches[1] } else { Say $s }
    }
} finally { $ErrorActionPreference = $old; Remove-Item $pyFile -ErrorAction SilentlyContinue }
$summary.Add("2. PDF bản scan còn trong data\docs\fta: $(if ($scanLine) { $scanLine } else { '?' })")

Say "`n== 3. Gỡ các bảng số liệu khỏi kho văn bản FTA trong database ==" "Cyan"
$cleanSql = @'
\set ON_ERROR_STOP 1
BEGIN;
CREATE TEMP TABLE _wrong ON COMMIT DROP AS
SELECT d.document_id, d.title,
       string_agg(DISTINCT regexp_replace(a.object_key, '^.*/', ''), ', ') AS file
FROM doc.documents d
JOIN catalog.source_datasets s ON s.dataset_id = d.dataset_id
JOIN doc.document_versions v ON v.document_id = d.document_id
JOIN ingest.raw_assets a ON a.raw_asset_id = v.raw_asset_id
WHERE s.dataset_code = 'VN_LEGAL_FTA_TEXTS' AND d.doc_number IS NULL
GROUP BY d.document_id, d.title, d.canonical_url
HAVING bool_or(regexp_replace(a.object_key, '^.*/', '') ~* '^(customs|nso)_')
    OR coalesce(d.canonical_url, '') ~* '^file:(customs|nso)_';
CREATE TEMP TABLE _wrong_chunks ON COMMIT DROP AS
SELECT c.chunk_id FROM doc.document_chunks c
JOIN doc.document_versions v ON v.version_id = c.version_id
WHERE v.document_id IN (SELECT document_id FROM _wrong);
\echo 'Văn bản không phải thông tư FTA, gỡ khỏi kho văn bản:'
SELECT w.file, left(w.title, 60) AS title,
       (SELECT count(*) FROM doc.document_chunks c JOIN doc.document_versions v ON v.version_id = c.version_id
        WHERE v.document_id = w.document_id) AS doan
FROM _wrong w ORDER BY 1;
-- Qdrant: hàng đợi xóa điểm, bước 4 chạy python -m mi.docs.index
INSERT INTO ops.index_outbox (op, chunk_ids, reason)
SELECT 'delete', array_agg(chunk_id), 'erasure' FROM _wrong_chunks HAVING count(*) > 0;
-- Bằng chứng chỉ được thêm, không được sửa: che đoạn trích và ghi lý do 'error'
UPDATE evidence.evidence_items SET quote_excerpt = NULL, redacted_at = now(), redaction_reason = 'error'
WHERE kind = 'chunk' AND redacted_at IS NULL AND target_id IN (SELECT chunk_id FROM _wrong_chunks);
DELETE FROM evidence.source_credibility_assessments WHERE document_id IN (SELECT document_id FROM _wrong);
DELETE FROM doc.documents WHERE document_id IN (SELECT document_id FROM _wrong);
SELECT (SELECT count(*) FROM _wrong) AS van_ban_da_go, (SELECT count(*) FROM _wrong_chunks) AS doan_da_go;
COMMIT;
'@
$code = SqlFile $cleanSql
$summary.Add("3. Gỡ khỏi database: $(if ($code -eq 0) { 'OK' } else { 'LỖI, xem phía trên' })")

Say "`n== 4. Xóa các đoạn đó trên Qdrant (python -m mi.docs.index) ==" "Cyan"
$pending = Q "SELECT count(*) FROM ops.index_outbox WHERE processed_at IS NULL"
if ($pending -and $pending -ne "0") {
    $code = Exec "python" @("-m", "mi.docs.index")
    $summary.Add("4. Qdrant: $(if ($code -eq 0) { 'OK' } else { 'LỖI, xem ops.index_outbox.last_error' })")
} else {
    Say "Không có việc nào chờ."
    $summary.Add("4. Qdrant: không có việc chờ")
}

Say "`n== 5. Kiểm tra lại ==" "Cyan"
Exec "psql" @("-X", "-d", $db, "-c", "SELECT d.title, d.doc_number, count(c.chunk_id) AS chunks FROM doc.documents d JOIN catalog.source_datasets s ON s.dataset_id = d.dataset_id LEFT JOIN doc.document_versions v ON v.document_id = d.document_id AND v.is_current LEFT JOIN doc.document_chunks c ON c.version_id = v.version_id WHERE s.dataset_code = 'VN_LEGAL_FTA_TEXTS' GROUP BY 1, 2 ORDER BY 2, 1;") | Out-Null
Exec "psql" @("-X", "-d", $db, "-c", "SELECT op, count(*) FILTER (WHERE processed_at IS NULL) AS dang_cho, count(*) FILTER (WHERE processed_at IS NOT NULL) AS xong, max(last_error) AS loi FROM ops.index_outbox GROUP BY op ORDER BY op;") | Out-Null
$docsLeft = Q "SELECT count(*) FROM doc.documents d JOIN catalog.source_datasets s ON s.dataset_id = d.dataset_id WHERE s.dataset_code = 'VN_LEGAL_FTA_TEXTS'"
$pointsAfter = QdrantFtaPoints
Say "Văn bản còn trong kho FTA: $docsLeft; điểm FTA trên Qdrant: trước $pointsBefore, sau $pointsAfter"
$summary.Add("5. Còn lại: $docsLeft văn bản trong kho FTA; Qdrant $pointsBefore -> $pointsAfter điểm")

Say "`n== Tóm tắt ==" "Cyan"
foreach ($s in $summary) { Say $s }
Say "Số liệu Hải quan/NSO trong bảng số không đổi; golden set xuất khẩu vẫn chạy như cũ."
Say "Nhật ký đầy đủ: $log"
Say "Gửi em file nhật ký đó."
