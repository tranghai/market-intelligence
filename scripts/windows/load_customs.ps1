# Xuất khẩu và nhập khẩu theo Hải quan từ 1/2024: tải biểu theo nhóm hàng (015.T xuất, 016.T nhập) và theo nước
# (020.T xuất, 021.T nhập), lấy bản chính thức nếu đã đăng, rồi đến bản điều chỉnh, rồi đến bản sơ bộ; nạp vào database, in bảng kiểm, chạy golden set nhập khẩu. Hai chiều đi cùng một đường.
#   powershell -ExecutionPolicy Bypass -File .\scripts\windows\load_customs.ps1            # cả hai chiều
#   powershell -ExecutionPolicy Bypass -File .\scripts\windows\load_customs.ps1 -Flow M    # chỉ nhập khẩu (X: chỉ xuất khẩu)
# MinIO chưa chạy thì script tự bật Docker. Tải chậm có chủ ý (10 giây một lần, tối đa 200 lần một ngày), một lượt khoảng 40 phút.
# Chạy lại nhiều lần được: biểu đã tải và đã nạp thì bỏ qua. Mỗi tháng chạy lại để lấy biểu mới.
# Log: logs\load_customs_<ngày giờ>.txt
param([string]$Repo, [ValidateSet("MX", "M", "X")][string]$Flow = "MX")
if (-not $Repo) { $Repo = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent }
. (Join-Path $PSScriptRoot "_common.ps1")
New-Item -ItemType Directory -Force logs | Out-Null
$log = Join-Path $Repo ("logs\load_customs_{0:yyyyMMdd_HHmm}.txt" -f (Get-Date))
function Say([string]$s) { Write-Host $s; [IO.File]::AppendAllText($log, $s + "`r`n", (New-Object Text.UTF8Encoding $false)) }
function Exec([string]$exe, [string[]]$argv) {
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    # Windows PowerShell ghi dòng trống của stderr thành tên lớp RemoteException
    & $exe @argv 2>&1 | ForEach-Object { $t = "$_"; if ($t -ne "System.Management.Automation.RemoteException") { Say $t } }
    $script:code = $LASTEXITCODE; $ErrorActionPreference = $old
}

if (-not (StartServices)) { Say "DỪNG: MinIO chưa chạy. Mở Docker Desktop, chạy docker compose up -d ở thư mục repo rồi chạy lại."; exit 1 }

Say "== 1. Migration 0017 đến 0019 =="
Push-Location (Join-Path $Repo "db")
try {
    foreach ($m in @("0017_customs_imports.sql", "0018_imports_like_exports.sql", "0019_mirror_hkg_can.sql")) {
        Exec "psql" @("-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", $db, "-f", "migrations/$m")
        if ($code -ne 0) { Say "DỪNG: migration $m lỗi."; exit 1 }
    }
} finally { Pop-Location }

Say "`n== 2. Tải và nạp biểu Hải quan =="
Exec "python" @("scripts/fetch_customs_tables.py", "--flow", $Flow)
$fetch = $code

Say "`n== 3. Từng tháng: đủ chưa, có tự khớp không =="
Exec "psql" @("-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", $db, "-f", "db/checks/customs_coverage.sql")

if (($Flow -ne "X") -and (EnvValue "MI_GATEWAY_DSN")) {
    Say "`n== 4. Golden set nhập khẩu =="
    Exec "python" @("-m", "mi.eval.golden_check", "--file", "evals/golden/import_w1.yaml")
}

$text = switch ($fetch) { 0 { "XONG" } 2 { "CHƯA ĐỦ, ngày mai chạy lại script này để tải tiếp" } 3 { "THIẾU vài biểu (dòng THIẾU hoặc CHƯA ĐĂNG ở trên), các biểu khác đã nạp" } default { "CÓ LỖI, xem ở trên" } }
Say "`nKết quả: $text"
Say "Log: $log"
exit $fetch
