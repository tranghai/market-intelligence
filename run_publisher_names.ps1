<#
  Đổi tên nguồn trong trích dẫn thành "Cục Hải quan" và "Cục Thống kê" (migration 0015).
  Để file này và publisher_names.patch ở thư mục gốc của repo, rồi chạy:
    powershell -ExecutionPolicy Bypass -File .\run_publisher_names.ps1
  Script dùng nhánh evidence-fix-clean (tự tạo từ origin/main nếu chưa có, chỉ lấy bản sửa evidence,
  không lấy commit 499752d), commit bản sửa ở đó. Không push. Chạy lại được.
#>
param([string]$Db = "mi", [string]$DbUser = "mi_owner", [string]$DbHost = "localhost", [string]$Port = "5432")

$ErrorActionPreference = "Continue"
Set-Location -Path $PSScriptRoot
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PGCLIENTENCODING = "UTF8"
$env:PYTHONIOENCODING = "utf-8"
$env:PGHOST = $DbHost; $env:PGPORT = $Port; $env:PGUSER = $DbUser; $env:PGDATABASE = $Db

New-Item -ItemType Directory -Force -Path logs | Out-Null
$log = Join-Path $PSScriptRoot ("logs\publisher_names_" + (Get-Date -Format "yyyyMMdd_HHmm") + ".txt")
function Say([string]$t) { Write-Host $t; Add-Content -Path $log -Value $t -Encoding UTF8 }
function Run([string]$cmd) {
  & cmd.exe /d /c "$cmd 2>&1" | ForEach-Object { Say ([string]$_) }
  $script:code = $LASTEXITCODE
}
function Stop-Here([string]$t) { Say "DUNG: $t"; Say "Nhật ký: $log"; exit 1 }

if (-not (Get-Command psql -ErrorAction SilentlyContinue)) {
  $bin = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue | Sort-Object FullName | Select-Object -Last 1
  if (-not $bin) { Stop-Here "Không tìm thấy psql.exe." }
  $env:Path = $bin.DirectoryName + ";" + $env:Path
}

Say "== 1. Kết nối database $Db bằng $DbUser =="
& psql -w -X -q -c "SELECT 1" *> $null
if ($LASTEXITCODE -ne 0) {
  $sec = Read-Host "Mật khẩu của $DbUser" -AsSecureString
  $env:PGPASSWORD = (New-Object System.Net.NetworkCredential("", $sec)).Password
  & psql -w -X -q -c "SELECT 1" *> $null
  if ($LASTEXITCODE -ne 0) { Stop-Here "Không kết nối được database." }
}
Say "Kết nối được."

Say "== 2. Nhánh evidence-fix-clean =="
if (-not (Test-Path "publisher_names.patch")) { Stop-Here "Thiếu file publisher_names.patch ở thư mục gốc repo." }
if (git status --porcelain --untracked-files=no) { Stop-Here "Có file đang sửa dở. Commit hoặc stash trước rồi chạy lại." }
Run "git fetch origin"
& git show-ref --verify --quiet refs/heads/evidence-fix-clean
if ($LASTEXITCODE -eq 0) { Run "git switch evidence-fix-clean" }
else { Run "git switch --no-track -c evidence-fix-clean origin/main" }
if ($code -ne 0) { Stop-Here "Không chuyển được sang nhánh evidence-fix-clean." }
if (-not (Test-Path "db\migrations\0014_evidence_for_numbers.sql")) {
  Run "git cherry-pick evidence-for-every-number"
  if ($code -ne 0) { Run "git cherry-pick --abort"; Stop-Here "Không lấy được bản sửa evidence từ nhánh evidence-for-every-number." }
}

Say "== 3. Áp dụng bản sửa tên nguồn =="
if (Test-Path "db\migrations\0015_publisher_names.sql") { Say "Đã có, bỏ qua." }
else {
  if (Get-ChildItem "db\migrations\0015_*.sql" -ErrorAction SilentlyContinue) { Stop-Here "Đã có migration 0015 khác." }
  Run "git am --3way publisher_names.patch"
  if ($code -ne 0) { Run "git am --abort"; Stop-Here "Bản sửa không khớp với code trên máy." }
}

Say "== 4. Migration 0015 =="
Run "psql -w -X -P pager=off -v ON_ERROR_STOP=1 -f db\migrations\0015_publisher_names.sql"
if ($code -ne 0) { Stop-Here "Migration 0015 lỗi; giao dịch đã được hủy." }

Say "== 5. Trích dẫn sau khi sửa =="
$out = & cmd.exe /d /c "python -m mi.gateway.smoke 2>&1"
if ($LASTEXITCODE -ne 0) { $out | ForEach-Object { Say ([string]$_) }; Stop-Here "Smoke test lỗi." }
$out | Where-Object { $_ -match 'rows with evidence|"citation"|"origin_publisher"' } | ForEach-Object { Say ([string]$_) }
if ($out -match '"(citation|origin_publisher)".*VERIFY') { Say "CANH BAO: trích dẫn vẫn còn chữ VERIFY." }

Say "== 6. Golden set xuất khẩu =="
$gold = & cmd.exe /d /c "python -m mi.eval.golden_check 2>&1"
$ok = $LASTEXITCODE
$gold | Where-Object { $_ -match '^(DIFF|MISSING|MANUAL \d)|Error' } | ForEach-Object { Say ([string]$_) }
if ($ok -ne 0) { Say "CANH BAO: golden set có câu không đạt." }

Say "== 7. Các commit sẽ được push (phải không có 499752d) =="
Run "git log --oneline origin/main..HEAD"
Say ""
Say "Xong. Đưa lên GitHub: git push -u origin evidence-fix-clean, rồi mở PR."
Say "Nhật ký: $log"
