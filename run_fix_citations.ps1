<#
  Chạy MỘT LẦN sau khi merge PR "sửa trích dẫn FTA": migration 0016, ghi link nguồn, chia đoạn và embed lại
  văn bản FTA, kiểm golden set. Bật Docker (Qdrant, MinIO) trước, rồi ở thư mục gốc repo:
    powershell -ExecutionPolicy Bypass -File .\run_fix_citations.ps1
  Không xóa file nào. Chạy lại được: văn bản đã chia đoạn theo cách mới sẽ được bỏ qua.
  Draft by Claude, 2026-12-23.
#>
$ErrorActionPreference = "Continue"
Set-Location -Path $PSScriptRoot
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PGCLIENTENCODING = "UTF8"
$env:PYTHONIOENCODING = "utf-8"
$utf8 = New-Object System.Text.UTF8Encoding($false)

New-Item -ItemType Directory -Force -Path logs | Out-Null
$log = Join-Path $PSScriptRoot ("logs\fix_citations_" + (Get-Date -Format "yyyyMMdd_HHmm") + ".txt")
function Say([string]$t) { Write-Host $t; Add-Content -Path $log -Value $t -Encoding UTF8 }
function Run([string]$cmd) {
  & cmd.exe /d /c "$cmd 2>&1" | Where-Object { "$_".Trim() -and "$_" -notmatch '\d+%\|' } | ForEach-Object { Say ([string]$_) }
  $script:code = $LASTEXITCODE
}
function Stop-Here([string]$t) { Say "DUNG: $t"; Say "Nhật ký: $log"; exit 1 }

if (-not (Test-Path ".env")) { Stop-Here "Không thấy .env. Chạy script ở thư mục gốc repo." }
$envText = [IO.File]::ReadAllText((Join-Path $PSScriptRoot ".env"))
function EnvValue([string]$name) {
  $m = [regex]::Match($envText, "(?m)^\s*$name=(.*?)\s*$")
  if ($m.Success) { return $m.Groups[1].Value.Trim('"', "'") } else { return $null }
}
foreach ($pair in @(@("PGHOST", "PG_HOST"), @("PGPORT", "PG_PORT"), @("PGUSER", "PG_USER"), @("PGPASSWORD", "PG_PASSWORD"))) {
  $cur = [Environment]::GetEnvironmentVariable($pair[0]); $val = EnvValue $pair[1]
  if (-not $cur -and $val) { [Environment]::SetEnvironmentVariable($pair[0], $val) }
}
if (-not $env:PGHOST) { $env:PGHOST = "localhost" }
$db = EnvValue "MI_DB"; if (-not $db) { $db = "mi" }
$env:PGDATABASE = $db
$qPort = EnvValue "QDRANT_HTTP_PORT"; if (-not $qPort) { $qPort = "6333" }
$env:MI_QDRANT_URL = "http://localhost:$qPort"
if (-not (Get-Command psql -ErrorAction SilentlyContinue)) {
  $bin = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue | Sort-Object FullName | Select-Object -Last 1
  if (-not $bin) { Stop-Here "Không tìm thấy psql.exe." }
  $env:Path = $bin.DirectoryName + ";" + $env:Path
}

Say "== 1. Kiểm tra trước khi chạy =="
if (-not (Test-Path "db\migrations\0016_market_names.sql")) { Stop-Here "Code trên máy chưa có bản sửa: merge PR, rồi git switch main và git pull." }
& psql -w -X -q -c "SELECT 1" *> $null
if ($LASTEXITCODE -ne 0) { Stop-Here "Không kết nối được database (PG_USER/PG_PASSWORD trong .env)." }
try { Invoke-RestMethod -TimeoutSec 10 -Uri "$($env:MI_QDRANT_URL)/collections" | Out-Null } catch { Stop-Here "Qdrant chưa chạy ở $($env:MI_QDRANT_URL): bật Docker trước." }
Say "Database $db và Qdrant $($env:MI_QDRANT_URL): kết nối được."

Say "== 2. Migration 0016 (tên thị trường có dấu) =="
Run "psql -w -X -P pager=off -v ON_ERROR_STOP=1 -f db\migrations\0016_market_names.sql"
if ($code -ne 0) { Stop-Here "Migration 0016 lỗi; giao dịch đã được hủy." }

Say "== 3. Ghi link nguồn vào sources.txt =="
$cus = "https://files.customs.gov.vn/CustomsCMS/TONG_CUC/"
$gaz = "https://g7.cdnchinhphu.vn/api/download/stream?Url="
$links = @{
  "data\customs\new" = [ordered]@{
    "customs_015T_T12-2024.pdf"           = $cus + "2025/1/10/2024-t12-2x(vn-sb).pdf"
    "customs_015T_T12-2025.pdf"           = $cus + "2026/1/7/2025-t12-2x(vn-sb).pdf"
    "customs_015T_2026_moinhat.pdf"       = $cus + "2026/12/4/2026-t11-2x(vn-sb).pdf"
    "customs_020T_T12-2024_chinhthuc.pdf" = $cus + "2025/5/13/2024-T12T-5X(VN-CT).pdf"
  }
  "data\docs\fta" = [ordered]@{
    "CPTPP_06-2020_TT-BCT.pdf" = $gaz + "wrAnHONIk_iV30imFi4FfAVl7oUvg5QpvcKV9XhqlQlmtiKkfWjxBaUmKVnIrT9UdHxdBrnc5oPt71sR7fxP71ZkvsxACRguTLfwnUw1H7WDyQwCjfgpicQEGz3cOCPoyDzPVO9JQsk8Ta3OJAC8Ug~~&file_name=2020_561+%2B+562_06-2020-TT-BCT.pdf"
    "CPTPP_55-2025_TT-BCT.pdf" = $gaz + "tm-8mq6BhNw0NbrKRhTDAQWsKg3tuqaY0aWypnY78U6M2BY68Ekp0Gvvr483flbRaBDyNWKS8rSLMqUXK5iJHoeL-_fToa8ySeoHzg4ZqzwaMVuAduiT5TEjMJXbwg0xhIAbe5Y2vxPmv3ZhExoc8A~~&file_name=2025_1663+%2B+1664_55-2025-TT-BCT.pdf"
  }
}
$known = @{}
foreach ($dir in $links.Keys) {
  if (-not (Test-Path $dir)) { Say "Không có thư mục $dir, bỏ qua."; continue }
  $list = Join-Path $PSScriptRoot "$dir\sources.txt"
  $map = [ordered]@{}
  if (Test-Path $list) {
    foreach ($line in [IO.File]::ReadAllLines($list)) {
      $p = ($line.Trim() -replace "^[-*]\s+", "").Split("|", 2)
      if ($p.Count -eq 2 -and $p[0].Trim()) { $map[$p[0].Trim()] = $p[1].Trim() }
    }
    Copy-Item $list "$list.bak" -Force
  }
  foreach ($name in $links[$dir].Keys) {
    if ((Test-Path (Join-Path $dir $name)) -and -not $map[$name]) { $map[$name] = $links[$dir][$name]; Say "Thêm link: $name" }
  }
  [IO.File]::WriteAllLines($list, [string[]]@($map.Keys | ForEach-Object { "$_|$($map[$_])" }), $utf8)
  $known[$dir] = $map
}

function Ingest([string]$dataset, [string]$dir, [string[]]$ext) {
  $argv = @("-m", "mi.ingest.run", "--dataset", $dataset)
  $files = @(Get-ChildItem $dir -File -ErrorAction SilentlyContinue | Where-Object { $ext -contains $_.Extension.ToLower() -and $_.Name -ne "sources.txt" -and ($dir -notlike "*fta" -or $_.Name -notmatch '^(customs|nso)_') })
  if (-not $files) { Say "Không có file trong $dir, bỏ qua."; $script:code = 0; return }
  foreach ($f in $files) {
    $u = $known[$dir][$f.Name]; if (-not $u) { $u = "file:" + $f.Name; Say "Chưa có link: $($f.Name)" }
    $argv += @("--file", $f.FullName, "--source-url", $u)
  }
  & python @argv | ForEach-Object { Say ([string]$_) }
  $script:code = $LASTEXITCODE
}

Say "== 4. Bảng Hải quan: đọc lại để ghi link (số không đổi) =="
Ingest "VN_CUSTOMS_TRADE_MONTHLY" "data\customs\new" @(".pdf")
if ($code -ne 0) { Say "CANH BAO: đọc lại bảng Hải quan lỗi; số đã có trong database giữ nguyên." }

Say "== 5. Văn bản FTA: chia đoạn lại =="
Ingest "VN_LEGAL_FTA_TEXTS" "data\docs\fta" @(".pdf", ".docx", ".html", ".htm", ".txt", ".md")
if ($code -ne 0) { Stop-Here "Nạp văn bản không thành công." }

Say "== 6. Embed lại (CPU, lần trước khoảng 40 phút; đừng tắt cửa sổ) =="
Run "python -m mi.docs.index"
if ($code -ne 0) { Stop-Here "Index lỗi. Chạy lại script để làm tiếp phần còn lại." }

Say "== 7. Kiểm tra =="
$sql = @'
\echo '-- Văn bản: mỗi số hiệu chỉ một dòng (03/2019 có thêm 2 phụ lục), link không còn "file:" trừ khi chưa có link'
SELECT d.doc_number, d.title, v.version_no AS ban, count(c.chunk_id) AS doan, count(c.indexed_at) AS da_index, left(d.canonical_url, 45) AS link
FROM doc.documents d JOIN doc.document_versions v ON v.document_id = d.document_id AND v.is_current
LEFT JOIN doc.document_chunks c ON c.version_id = v.version_id
JOIN catalog.source_datasets s ON s.dataset_id = d.dataset_id
WHERE s.dataset_code = 'VN_LEGAL_FTA_TEXTS' GROUP BY 1, 2, 3, d.canonical_url ORDER BY 1, 2;
\echo '-- RCEP 05/2022: nhãn của các đoạn Điều 5 đến Điều 9'
SELECT c.section_path[array_length(c.section_path, 1)] AS nhan, left(replace(c.text, E'\n', ' '), 60) AS dau_doan
FROM doc.document_chunks c JOIN doc.document_versions v ON v.version_id = c.version_id AND v.is_current
JOIN doc.documents d ON d.document_id = v.document_id
WHERE d.doc_number = '05/2022/TT-BCT' AND c.section_path[array_length(c.section_path, 1)] ~ '^Điều [5-9]\.' ORDER BY c.chunk_no;
\echo '-- Bảng Hải quan: link nguồn'
SELECT a.object_key ~ 'customs_' AS bang, left(a.source_url, 100) AS link FROM ingest.raw_assets a JOIN catalog.source_datasets s USING (dataset_id)
WHERE s.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY' ORDER BY a.fetched_at;
'@
$f1 = Join-Path $env:TEMP "mi_fix_citations.sql"
[IO.File]::WriteAllText($f1, $sql, $utf8)
Run "psql -w -X -P pager=off -f ""$f1"""

Say "== 8. Golden set =="
Run "python -m mi.eval.golden_check --retrieval"
Say ""
Say "Xong. Nhật ký: $log"
