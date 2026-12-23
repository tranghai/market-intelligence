# Nhập khẩu 2024-2026 từ Hải quan: tải biểu 016.T (theo nhóm hàng) và 021.T (theo nước), nạp vào database, in bảng kiểm.
#   powershell -ExecutionPolicy Bypass -File .\scripts\windows\load_imports.ps1
# Cần MinIO (Docker) đang chạy. Tải chậm có chủ ý (10 giây một lần, tối đa 200 lần một ngày), nên có thể mất khoảng 40 phút.
# Chạy lại nhiều lần được: biểu đã tải và đã nạp thì bỏ qua. Log: logs\load_imports_<ngày giờ>.txt
param([string]$Repo)
if (-not $Repo) { $Repo = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent }
. (Join-Path $PSScriptRoot "_common.ps1")
New-Item -ItemType Directory -Force logs | Out-Null
$log = Join-Path $Repo ("logs\load_imports_{0:yyyyMMdd_HHmm}.txt" -f (Get-Date))
function Say([string]$s) { Write-Host $s; [IO.File]::AppendAllText($log, $s + "`r`n", (New-Object Text.UTF8Encoding $false)) }
function Exec([string]$exe, [string[]]$argv) {
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    & $exe @argv 2>&1 | ForEach-Object { Say "$_" }
    $script:code = $LASTEXITCODE; $ErrorActionPreference = $old
}

Say "== 1. Migration 0017 =="
Push-Location (Join-Path $Repo "db")
try { Exec "psql" @("-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", $db, "-f", "migrations/0017_customs_imports.sql") } finally { Pop-Location }
if ($code -ne 0) { Say "DỪNG: migration 0017 lỗi."; exit 1 }

Say "`n== 2. Tải và nạp biểu nhập khẩu =="
Exec "python" @("scripts/fetch_customs_imports.py")
$fetch = $code

Say "`n== 3. Nhập khẩu từng tháng: đủ chưa, có tự khớp không =="
Exec "psql" @("-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", $db, "-f", "db/checks/import_coverage.sql")

Say ("`nKết quả: " + $(if ($fetch -eq 0) { "XONG" } elseif ($fetch -eq 2) { "CHƯA ĐỦ, ngày mai chạy lại script này để tải tiếp" } elseif ($fetch -eq 3) { "THIẾU vài biểu (dòng THIẾU ở trên), các biểu khác đã nạp" } else { "CÓ LỖI, xem ở trên" }))
Say "Log: $log"
exit $fetch
