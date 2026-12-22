<#
  Tải văn bản FTA có chữ, nạp vào database và Qdrant, kiểm golden set FTA; kèm migration 0015 (tên nguồn).
  Để file này và fta_texts.patch ở thư mục gốc của repo, bật Docker (Qdrant, MinIO), rồi chạy:
    powershell -ExecutionPolicy Bypass -File .\run_fta_texts.ps1
  Script tạo nhánh fta-texts-and-names từ origin/main và commit bản sửa ở đó. Không push, không xóa file:
  PDF scan được chuyển sang data\docs\fta_scan. Chạy lại được.
#>
$ErrorActionPreference = "Continue"
Set-Location -Path $PSScriptRoot
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PGCLIENTENCODING = "UTF8"
$env:PYTHONIOENCODING = "utf-8"
$branch = "fta-texts-and-names"

New-Item -ItemType Directory -Force -Path logs | Out-Null
$log = Join-Path $PSScriptRoot ("logs\fta_texts_" + (Get-Date -Format "yyyyMMdd_HHmm") + ".txt")
function Say([string]$t) { Write-Host $t; Add-Content -Path $log -Value $t -Encoding UTF8 }
function Run([string]$cmd) {
  & cmd.exe /d /c "$cmd 2>&1" | Where-Object { "$_" -notmatch '\d+%\|' } | ForEach-Object { Say ([string]$_) }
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

Say "== 1. Database $db và Qdrant $($env:MI_QDRANT_URL) =="
& psql -w -X -q -c "SELECT 1" *> $null
if ($LASTEXITCODE -ne 0) { Stop-Here "Không kết nối được database (PG_USER/PG_PASSWORD trong .env)." }
try { Invoke-RestMethod -TimeoutSec 10 -Uri "$($env:MI_QDRANT_URL)/collections" | Out-Null } catch { Stop-Here "Qdrant chưa chạy ở $($env:MI_QDRANT_URL): bật Docker trước." }
Say "Kết nối được."

Say "== 2. Nhánh $branch và bản sửa =="
Run "git fetch origin"
$now = (& git rev-parse --abbrev-ref HEAD)
if (($now -eq $branch) -and (Test-Path "scripts\fetch_fta_texts.py")) { Say "Đã có bản sửa, bỏ qua." }
else {
  if (git status --porcelain --untracked-files=no) { Stop-Here "Có file đang sửa dở. Commit hoặc stash trước rồi chạy lại." }
  & git show-ref --verify --quiet "refs/heads/$branch"
  if ($LASTEXITCODE -eq 0) { Run "git switch $branch" } else { Run "git switch --no-track -c $branch origin/main" }
  if ($code -ne 0) { Stop-Here "Không chuyển được sang nhánh $branch." }
  if (-not (Test-Path "scripts\fetch_fta_texts.py")) {
    if (-not (Test-Path "fta_texts.patch")) { Stop-Here "Thiếu file fta_texts.patch ở thư mục gốc repo." }
    Run "git am --3way fta_texts.patch"
    if ($code -ne 0) { Run "git am --abort"; Stop-Here "Bản sửa không khớp với code trên máy." }
  }
}

Say "== 3. Migration 0015 (tên nguồn trong trích dẫn) =="
Run "psql -w -X -P pager=off -v ON_ERROR_STOP=1 -f db\migrations\0015_publisher_names.sql"
if ($code -ne 0) { Stop-Here "Migration 0015 lỗi; giao dịch đã được hủy." }

Say "== 4. Tải và kiểm văn bản FTA =="
Run "python scripts\fetch_fta_texts.py"
if ($code -notin 0, 2) { Stop-Here "Bước tải văn bản lỗi." }

Say "== 5. Danh mục ngày hiệu lực =="
Run "python -m mi.docs.legal_register"
if ($code -ne 0) { Stop-Here "Không nạp được danh mục văn bản." }

Say "== 6. Nạp văn bản vào database =="
$urls = @{}
$srcList = Join-Path $PSScriptRoot "data\docs\fta\sources.txt"
$lines = @(); if (Test-Path $srcList) { $lines = [IO.File]::ReadAllLines($srcList) }
foreach ($line in $lines) {
  $p = $line.Trim().Split("|", 2)
  if ($p.Count -eq 2) { $urls[$p[0].Trim()] = $p[1].Trim() }
}
$argv = @("-m", "mi.ingest.run", "--dataset", "VN_LEGAL_FTA_TEXTS")
$files = @(Get-ChildItem "data\docs\fta" -File | Where-Object { $_.Extension -in ".pdf", ".docx", ".html", ".htm", ".txt", ".md" -and $_.Name -ne "sources.txt" -and $_.Name -notmatch '^(customs|nso)_' })
if (-not $files) { Stop-Here "Không có văn bản nào trong data\docs\fta." }
foreach ($f in $files) { $argv += @("--file", $f.FullName, "--source-url", $(if ($urls[$f.Name]) { $urls[$f.Name] } else { "file:" + $f.Name })) }
& python @argv | ForEach-Object { Say ([string]$_) }
if ($LASTEXITCODE -ne 0) { Stop-Here "Nạp văn bản không thành công." }

Say "== 7. Embed bằng BGE-M3 và đưa lên Qdrant (CPU, có thể khá lâu; đừng tắt cửa sổ) =="
Run "python -m mi.docs.index"
if ($code -ne 0) { Stop-Here "Index lỗi. Chạy lại script để làm tiếp phần còn lại." }

Say "== 8. Văn bản trong database =="
$sql = @'
SELECT d.doc_number, d.title, v.page_count AS trang, count(c.chunk_id) AS doan, count(c.indexed_at) AS da_index,
       doc.legal_status(d.doc_number, current_date) AS hom_nay
FROM doc.documents d
JOIN doc.document_versions v ON v.document_id = d.document_id AND v.is_current
LEFT JOIN doc.document_chunks c ON c.version_id = v.version_id
JOIN catalog.source_datasets s ON s.dataset_id = d.dataset_id
WHERE s.dataset_code = 'VN_LEGAL_FTA_TEXTS' GROUP BY 1, 2, 3 ORDER BY 1, 2;
'@
$f1 = Join-Path $env:TEMP "mi_fta_docs.sql"
[IO.File]::WriteAllText($f1, $sql, (New-Object Text.UTF8Encoding $false))
Run "psql -w -X -P pager=off -f ""$f1"""

Say "== 9. Golden set FTA và xuất khẩu =="
Run "python -m mi.eval.golden_check --retrieval"

Say "== 10. Commit trên nhánh =="
Run "git log --oneline origin/main..HEAD"
Say ""
Say "Xong. Đưa lên GitHub: git push -u origin $branch, rồi mở PR."
Say "Nhật ký: $log"
