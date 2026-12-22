# Chạy sau khi anh merge PR 15 (Retrieval Gateway, ngày 6); merge thêm PR 16 thì script đối chiếu luôn golden set.
# Chạy ở thư mục gốc repo market-intelligence:
#   powershell -ExecutionPolicy Bypass -File <đường dẫn>\run_day6_gateway.ps1
#   thêm -Search nếu đã chạy run_day5_documents.ps1 (có văn bản FTA, Qdrant đang chạy)
# Chạy lại nhiều lần được: bước nào đã xong thì bỏ qua.
param([string]$Repo = (Get-Location).Path, [switch]$Search)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$env:PGCLIENTENCODING = "UTF8"
Set-Location $Repo
$envPath = Join-Path $Repo ".env"
if (-not (Test-Path $envPath)) { throw "Không thấy .env ở $Repo" }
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
function Run([string]$exe, [string[]]$argv) {
    & $exe @argv
    if ($LASTEXITCODE -ne 0) { throw "$exe $($argv -join ' ') lỗi (mã $LASTEXITCODE)" }
}
$db = EnvValue "MI_DB"; if (-not $db) { $db = "mi" }
# Qdrant của dự án là container docker compose, ở cổng QDRANT_HTTP_PORT trong .env (mặc định 6333).
# MI_QDRANT_URL phải cùng cổng; nếu khác, script dùng cổng của docker compose cho mọi lệnh python bên dưới.
$qPort = EnvValue "QDRANT_HTTP_PORT"; if (-not $qPort) { $qPort = "6333" }
$qUrl = "http://localhost:$qPort"
$qEnv = EnvValue "MI_QDRANT_URL"
if ($qEnv -and $qEnv.TrimEnd("/") -ne $qUrl) { Write-Warning "MI_QDRANT_URL trong .env là $qEnv, nhưng Qdrant của dự án ở $qUrl (QDRANT_HTTP_PORT). Script dùng $qUrl; chạy fix_qdrant.ps1 để sửa .env." }
$env:MI_QDRANT_URL = $qUrl
function Q([string]$sql) {
    # SQL qua file UTF-8: Windows PowerShell đổi tham số dòng lệnh sang bảng mã ANSI, nên chữ có dấu trong -c tới psql bị hỏng
    $tmp = [IO.Path]::GetTempFileName()
    [IO.File]::WriteAllText($tmp, $sql, (New-Object Text.UTF8Encoding $false))
    try { $out = & psql -X -A -t -v ON_ERROR_STOP=1 -d $db -f $tmp } finally { Remove-Item $tmp -ErrorAction SilentlyContinue }
    if ($LASTEXITCODE -ne 0) { throw "psql lỗi: $sql" }
    return ("$out").Trim()
}

Write-Host "== 1. Lấy code mới và cài package (thêm mcp 1.30) ==" -ForegroundColor Cyan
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
    $envText += "`r`n# Retrieval Gateway (PR 15)`r`nMI_GATEWAY_DSN=host=$($env:PGHOST) port=$pgPort dbname=$db user=mi_app_login password=$newPw`r`nMI_TENANT_ID=`r`nMI_GATEWAY_MAX_CALLS=200`r`n"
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
    Write-Host "== 5. Golden set: đối chiếu đáp án với database (có sau khi merge PR 16) ==" -ForegroundColor Cyan
    & python -m mi.eval.golden_check
    if ($LASTEXITCODE -ne 0) { Write-Warning "Có câu chưa PASS, gửi em phần in ở trên." }
}

Write-Host ""
Write-Host "Xong. Muốn bấm thử từng tool bằng tay (cần Node.js):" -ForegroundColor Green
Write-Host "  npx @modelcontextprotocol/inspector python -m mi.gateway"
