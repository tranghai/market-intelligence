<#
  Sửa lỗi evidence_id trống: áp dụng evidence_fix.patch, chạy migration 0014 và kiểm lại.
  Để file này và evidence_fix.patch ở thư mục gốc của repo, rồi chạy:
    powershell -ExecutionPolicy Bypass -File .\run_evidence_fix.ps1
  Script tạo nhánh evidence-for-every-number và commit ở đó; không push, không xóa dữ liệu.
  Chạy lại được: bước nào đã xong sẽ được bỏ qua.
#>
param([string]$Db = "mi", [string]$DbUser = "mi_owner", [string]$DbHost = "localhost", [string]$Port = "5432")

$ErrorActionPreference = "Continue"
Set-Location -Path $PSScriptRoot
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$env:PGCLIENTENCODING = "UTF8"
$env:PYTHONIOENCODING = "utf-8"
$env:PGHOST = $DbHost; $env:PGPORT = $Port; $env:PGUSER = $DbUser; $env:PGDATABASE = $Db

New-Item -ItemType Directory -Force -Path logs | Out-Null
$log = Join-Path $PSScriptRoot ("logs\evidence_fix_" + (Get-Date -Format "yyyyMMdd_HHmm") + ".txt")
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

Say "== 2. Commit ở máy chưa có trên GitHub =="
Run "git log --oneline origin/main..main"

Say "== 3. Áp dụng bản sửa =="
if (Test-Path "db\migrations\0014_evidence_for_numbers.sql") {
  Say "Bản sửa đã có trong thư mục, bỏ qua."
} else {
  if (Get-ChildItem "db\migrations\0014_*.sql" -ErrorAction SilentlyContinue) { Stop-Here "Đã có migration 0014 khác; cần đổi số cho bản sửa này." }
  if (-not (Test-Path "evidence_fix.patch")) { Stop-Here "Thiếu file evidence_fix.patch ở thư mục gốc repo." }
  if (git status --porcelain --untracked-files=no) { Stop-Here "Có file đang sửa dở. Commit hoặc stash trước rồi chạy lại." }
  Run "git switch -c evidence-for-every-number"
  if ($code -ne 0) { Stop-Here "Không tạo được nhánh evidence-for-every-number." }
  Run "git am --3way evidence_fix.patch"
  if ($code -ne 0) { Run "git am --abort"; Stop-Here "Bản sửa không khớp với code trên máy." }
}

$sqlMissing = @'
SELECT d.dataset_code, count(*) AS so_dong, count(*) FILTER (WHERE e.target_id IS NULL) AS thieu_evidence
FROM (SELECT flow_id AS id, dataset_id FROM obs.trade_flows WHERE is_latest
      UNION ALL SELECT observation_id, dataset_id FROM obs.indicator_observations WHERE is_latest) n
JOIN catalog.source_datasets d USING (dataset_id)
LEFT JOIN (SELECT DISTINCT target_id FROM evidence.evidence_items) e ON e.target_id = n.id
GROUP BY 1 ORDER BY 1;
'@
$sqlTextile = @'
\echo '-- Dệt may Việt Nam -> Trung Quốc, Hồng Kông: Hải quan (FOB)'
SELECT extract(year FROM t.period_start)::int AS nam, pg.code AS thi_truong, d.dataset_code, round(t.trade_value_usd/1e6,1) AS trieu_usd
FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id)
JOIN ref.classification_codes c USING (class_id) JOIN ref.geographies pg ON pg.geo_id = t.partner_geo_id
WHERE t.is_latest AND t.frequency = 'Y' AND t.flow_code = 'X' AND t.dimensions = '{}'::jsonb
  AND c.system_code = 'VN_CUSTOMS_GOODS' AND c.code = 'TEXTILES' AND pg.code IN ('CHN','HKG') ORDER BY 2, 1, 3;
\echo '-- Cùng nhóm, tổng theo Comtrade (codes_found phải gần bằng codes_expected)'
SELECT extract(year FROM period_start)::int AS nam, dataset_code, reporter, partner, round(trade_value_usd/1e6,1) AS trieu_usd, codes_found, codes_expected
FROM obs.v_comtrade_by_customs_group
WHERE group_code = 'TEXTILES' AND (reporter IN ('CHN','HKG') OR partner IN ('CHN','HKG')) ORDER BY 2, 3, 4, 1;
\echo '-- Trung Quốc báo nhập từ Việt Nam 2025: 15 mã lớn nhất trong nhóm'
SELECT c.code AS hs, round(t.trade_value_usd/1e6,1) AS trieu_usd
FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id) JOIN ref.classification_codes c USING (class_id)
JOIN ref.geographies rg ON rg.geo_id = t.reporter_geo_id
JOIN (SELECT DISTINCT cmd_code FROM ref.v_customs_group_comtrade_codes WHERE group_code = 'TEXTILES') v ON v.cmd_code = c.code
WHERE t.is_latest AND d.dataset_code = 'UNCOMTRADE_PARTNER_MIRROR' AND rg.code = 'CHN' AND t.period_start = '2025-01-01' AND t.frequency = 'Y'
ORDER BY t.trade_value_usd DESC NULLS LAST LIMIT 15;
'@
$utf8 = New-Object System.Text.UTF8Encoding($false)
$f1 = Join-Path $env:TEMP "mi_missing_evidence.sql"; [System.IO.File]::WriteAllText($f1, $sqlMissing, $utf8)
$f2 = Join-Path $env:TEMP "mi_textile_china.sql";   [System.IO.File]::WriteAllText($f2, $sqlTextile, $utf8)

Say "== 4. Số dòng thiếu evidence, trước khi sửa =="
Run "psql -w -X -P pager=off -f ""$f1"""

Say "== 5. Migration 0014 =="
Run "psql -w -X -v ON_ERROR_STOP=1 -f db\migrations\0014_evidence_for_numbers.sql"
if ($code -ne 0) { Stop-Here "Migration 0014 lỗi; giao dịch đã được hủy, dữ liệu giữ nguyên." }

Say "== 6. Số dòng thiếu evidence, sau khi sửa (phải là 0) =="
Run "psql -w -X -P pager=off -f ""$f1"""

Say "== 7. Gateway: số dataset, evidence của thị trường lớn, get_evidence =="
Run "python -m mi.gateway.smoke"
if ($code -ne 0) { Say "CANH BAO: smoke test lỗi." }

Say "== 8. Golden set =="
Run "python -m mi.eval.golden_check"
if ($code -ne 0) { Say "CANH BAO: golden set có câu không đạt." }

Say "== 9. Dệt may sang Trung Quốc: Hải quan và Comtrade =="
Run "psql -w -X -P pager=off -f ""$f2"""

Say ""
Say "Xong. Đưa lên GitHub: git push -u origin evidence-for-every-number, rồi mở PR."
Say "Nhật ký: $log"
