# Phần dùng chung của các script trong scripts\windows, nạp bằng dot-source sau khi đã có $Repo.
# Đặt bảng mã UTF-8, đọc .env, kết nối PostgreSQL (PG_* trong .env), tìm psql, chọn đúng cổng Qdrant.
# Cung cấp: $envPath, $envText, $db, $qUrl và các hàm EnvValue, Run, Q.
$ErrorActionPreference = "Stop"
chcp 65001 > $null
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
$env:PGCLIENTENCODING = "UTF8"
Set-Location $Repo
$envPath = Join-Path $Repo ".env"
if (-not (Test-Path $envPath)) { throw "Không thấy .env ở $Repo. Tạo từ .env.example trước." }
$envText = [IO.File]::ReadAllText($envPath)
function EnvValue([string]$name) {
    $m = [regex]::Match($envText, "(?m)^\s*$name=(.*?)\s*$")
    if ($m.Success) { return $m.Groups[1].Value.Trim('"', "'") } else { return $null }
}
# PGHOST... đã đặt trong cửa sổ PowerShell thì giữ nguyên, nếu chưa thì lấy PG_HOST... trong .env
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
    if (-not $bin -or -not (Test-Path (Join-Path $bin "psql.exe"))) {
        throw "Không tìm thấy psql.exe. Thêm dòng PG_BIN=C:\Program Files\PostgreSQL\17\bin vào .env rồi chạy lại."
    }
    $env:Path = "$bin;$env:Path"
}
$db = EnvValue "MI_DB"; if (-not $db) { $db = "mi" }

# Qdrant của dự án là container docker compose, ở cổng QDRANT_HTTP_PORT trong .env (mặc định 6333).
# MI_QDRANT_URL phải cùng cổng; nếu khác, script dùng cổng của docker compose cho mọi lệnh python.
$qPort = EnvValue "QDRANT_HTTP_PORT"; if (-not $qPort) { $qPort = "6333" }
$qUrl = "http://localhost:$qPort"
$qEnv = EnvValue "MI_QDRANT_URL"
if ($qEnv -and $qEnv.TrimEnd("/") -ne $qUrl) { Write-Warning "MI_QDRANT_URL trong .env là $qEnv, nhưng Qdrant của dự án ở $qUrl (QDRANT_HTTP_PORT). Script dùng $qUrl; hãy sửa MI_QDRANT_URL trong .env." }
$env:MI_QDRANT_URL = $qUrl

function Run([string]$exe, [string[]]$argv) {   # chạy một lệnh, lỗi thì dừng
    & $exe @argv
    if ($LASTEXITCODE -ne 0) { throw "$exe $($argv -join ' ') lỗi (mã $LASTEXITCODE)" }
}
function Q([string]$sql) {   # một giá trị từ database, lỗi thì dừng
    # SQL qua file UTF-8: Windows PowerShell đổi tham số dòng lệnh sang bảng mã ANSI, nên chữ có dấu trong -c tới psql bị hỏng
    $tmp = [IO.Path]::GetTempFileName()
    [IO.File]::WriteAllText($tmp, $sql, (New-Object Text.UTF8Encoding $false))
    try { $out = & psql -X -A -t -v ON_ERROR_STOP=1 -d $db -f $tmp } finally { Remove-Item $tmp -ErrorAction SilentlyContinue }
    if ($LASTEXITCODE -ne 0) { throw "psql lỗi: $sql" }
    return ("$out").Trim()
}
