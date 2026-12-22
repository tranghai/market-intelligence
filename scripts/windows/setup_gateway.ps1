# Chuẩn bị và thử Retrieval Gateway: login mi_app_login, 4 tool qua MCP, golden set xuất khẩu.
#   powershell -ExecutionPolicy Bypass -File .\scripts\windows\setup_gateway.ps1
#   thêm -Search nếu đã nạp văn bản FTA và Qdrant đang chạy
# Chạy lại nhiều lần được: bước nào đã xong thì bỏ qua.
param([string]$Repo, [switch]$Search)
if (-not $Repo) { $Repo = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent }
. (Join-Path $PSScriptRoot "_common.ps1")

Write-Host "== 1. Lấy code mới và cài package ==" -ForegroundColor Cyan
Run git @("checkout", "main")
Run git @("pull", "--ff-only")
Run python @("-m", "pip", "install", "-e", ".")

Write-Host "== 2. Login mi_app_login cho gateway (đọc dữ liệu, không ghi được) ==" -ForegroundColor Cyan
$newPw = $null
$dsn = EnvValue "MI_GATEWAY_DSN"
if (-not $dsn -or $dsn -match "change-me") {
    $bytes = New-Object byte[] 18
    [Security.Cryptography.RNGCryptoServiceProvider]::new().GetBytes($bytes)
    $newPw = ($bytes | ForEach-Object { $_.ToString("x2") }) -join ""
    $pgPort = if ($env:PGPORT) { $env:PGPORT } else { "5432" }
    $envText = [regex]::Replace($envText, "(?m)^\s*(MI_GATEWAY_DSN|MI_TENANT_ID|MI_GATEWAY_MAX_CALLS)=.*(\r?\n)?", "")
    if ($envText.Length -gt 0 -and -not $envText.EndsWith("`n")) { $envText += "`r`n" }
    $envText += "`r`n# Retrieval Gateway`r`nMI_GATEWAY_DSN=host=$($env:PGHOST) port=$pgPort dbname=$db user=mi_app_login password=$newPw`r`nMI_TENANT_ID=`r`nMI_GATEWAY_MAX_CALLS=200`r`n"
    [IO.File]::WriteAllText($envPath, $envText, (New-Object Text.UTF8Encoding $false))
    Write-Host "Đã thêm MI_GATEWAY_DSN, MI_TENANT_ID, MI_GATEWAY_MAX_CALLS vào .env"
} elseif ((Q "SELECT count(*) FROM pg_roles WHERE rolname = 'mi_app_login'") -eq "0") {
    $m = [regex]::Match($dsn, "password=(\S+)"); if ($m.Success) { $newPw = $m.Groups[1].Value }
}
if ($newPw) {
    if ((Q "SELECT rolsuper OR rolcreaterole FROM pg_roles WHERE rolname = current_user") -ne "t") {
        throw "$($env:PGUSER) không có quyền tạo login. Đặt PG_USER/PG_PASSWORD thành postgres (hoặc user có CREATEROLE) rồi chạy lại."
    }
    Push-Location (Join-Path $Repo "db")
    try {
        Run psql @("-X", "-q", "-v", "ON_ERROR_STOP=1", "-d", $db, "-v", "app_pw=$newPw", "-v", "ingest_pw=",
                   "-v", "reviewer_pw=", "-v", "readonly_pw=", "-f", "../infra/dev_logins.sql")
    } finally { Pop-Location }
    "ALTER ROLE mi_app_login PASSWORD :'pw';" | & psql -X -q -v ON_ERROR_STOP=1 -d $db -v "pw=$newPw"
    if ($LASTEXITCODE -ne 0) { throw "Không đặt được mật khẩu mi_app_login" }
    Write-Host "Login mi_app_login sẵn sàng (mật khẩu chỉ nằm trong .env)."
} else { Write-Host "MI_GATEWAY_DSN đã có, giữ nguyên login." }
Q "SELECT 'mi_app_login thuộc mi_app: ' || pg_has_role('mi_app_login', 'mi_app', 'MEMBER')" | Write-Host

Write-Host "== 3. Thử 4 tool qua MCP ==" -ForegroundColor Cyan
$argv = @("-m", "mi.gateway.smoke")
if ($Search) { $argv += @("--search", "quy tắc xuất xứ hàng dệt may") }
Run python $argv

Write-Host "== 4. Nhật ký gọi tool trong database ==" -ForegroundColor Cyan
& psql -X -d $db -c "SELECT created_at, object_type AS tool, detail->>'rows' AS rows, detail->>'ms' AS ms FROM ops.audit_events WHERE actor = 'agent:gateway' ORDER BY created_at DESC LIMIT 6;"

if (Test-Path (Join-Path $Repo "src\mi\eval\golden_check.py")) {
    Write-Host "== 5. Golden set: đối chiếu đáp án với database ==" -ForegroundColor Cyan
    & python -m mi.eval.golden_check
    if ($LASTEXITCODE -ne 0) { Write-Warning "Có câu chưa PASS, xem phần in ở trên." }
}

Write-Host ""
Write-Host "Xong. Muốn bấm thử từng tool bằng tay (cần Node.js):" -ForegroundColor Green
Write-Host "  npx @modelcontextprotocol/inspector python -m mi.gateway"
