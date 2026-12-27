# Xuất khẩu và nhập khẩu theo Hải quan từ 1/2024: tải biểu theo nhóm hàng (015.T xuất, 016.T nhập) và theo nước
# (020.T xuất, 021.T nhập), lấy bản chính thức nếu đã đăng, rồi đến bản điều chỉnh, rồi đến bản sơ bộ; nạp vào
# database, in bảng kiểm, chạy golden set. Hai chiều đi cùng một đường.
#   powershell -ExecutionPolicy Bypass -File .\scripts\windows\load_customs.ps1            # cả hai chiều
#   powershell -ExecutionPolicy Bypass -File .\scripts\windows\load_customs.ps1 -Flow M    # chỉ nhập khẩu (X: chỉ xuất khẩu)
# MinIO chưa chạy thì script tự bật Docker. Tải chậm có chủ ý (10 giây một lần, tối đa 200 lần một ngày), một lượt khoảng 40 phút.
# Chạy lại nhiều lần được: biểu đã tải và đã nạp thì bỏ qua. Mỗi tháng chạy lại để lấy biểu mới.
# Log: logs\load_customs_<ngày giờ>.txt
param([string]$Repo, [ValidateSet("MX", "M", "X")][string]$Flow = "MX")
if (-not $Repo) { $Repo = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent }
. (Join-Path $PSScriptRoot "_common.ps1")
StartLog "load_customs"

if (-not (StartServices)) { Say "DỪNG: MinIO chưa chạy. Mở Docker Desktop, chạy docker compose up -d ở thư mục repo rồi chạy lại."; exit 1 }

Say "== 1. Migration 0017 đến 0019 =="
Migrate @("0017", "0018", "0019")

Say "`n== 2. Tải và nạp biểu Hải quan =="
$fetch = Exec "python" @("-m", "mi", "customs-tables", "--flow", $Flow)

Say "`n== 3. Từng tháng: đủ chưa, có tự khớp không =="
$null = Exec "psql" @("-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", $db, "-f", "db/checks/customs_coverage.sql")

$golden = $null
if (EnvValue "MI_GATEWAY_DSN") {
    Say "`n== 4. Golden set =="
    $argv = @("-m", "mi", "golden-check")
    if ($Flow -ne "M") { $argv += @("--file", "evals/golden/export_w1.yaml") }
    if ($Flow -ne "X") { $argv += @("--file", "evals/golden/import_w1.yaml") }
    $golden = Exec "python" $argv
}

$text = switch ($fetch) { 0 { "XONG" } 2 { "CHƯA ĐỦ, ngày mai chạy lại script này để tải tiếp" } 3 { "THIẾU vài biểu (dòng THIẾU hoặc CHƯA ĐĂNG ở trên), các biểu khác đã nạp" } default { "CÓ LỖI, xem ở trên" } }
Say "`nKết quả: $text"
if ($null -ne $golden) { Say "Golden set: $(if ($golden -eq 0) { 'ĐẠT HẾT' } else { 'có câu chưa đạt, xem ở trên' })" }
Say "Log: $log"
exit $fetch
