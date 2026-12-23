# Phần dùng chung của các script trong scripts\windows, nạp bằng dot-source sau khi đã có $Repo.
# Đặt bảng mã UTF-8, đọc .env, kết nối PostgreSQL (PG_* trong .env), tìm psql, chọn đúng cổng Qdrant.
# Cung cấp: $envPath, $envText, $db, $qUrl và các hàm EnvValue, Run, Q, StartServices.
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

function IsUp([string]$url) {
    if ($url -like "tcp:*") {       # chỉ xem cổng có mở không
        $tcp = New-Object Net.Sockets.TcpClient
        try { $tcp.Connect("127.0.0.1", [int]$url.Substring(4)); return $true } catch { return $false } finally { $tcp.Close() }
    }
    try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 5 -Uri $url | Out-Null; return $true } catch { return $false }
}
# MinIO (nơi lưu file gốc) và, với -Qdrant, cả Qdrant: đang chạy thì trả về $true ngay; chưa chạy thì mở Docker Desktop,
# docker compose up -d rồi chờ. Trả về $false nếu sau khoảng 5 phút vẫn không lên.
function StartServices([switch]$Qdrant) {
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    try {
        $need = @{}
        if ((EnvValue "MI_RAW_STORE") -ne "local" -and -not (EnvValue "MI_MINIO_ENDPOINT")) {
            $mPort = EnvValue "MINIO_API_PORT"; if (-not $mPort) { $mPort = "9000" }
            $need["minio"] = "tcp:$mPort"
        }
        if ($Qdrant) { $need["qdrant"] = "$qUrl/collections" }
        $down = @($need.Keys | Where-Object { -not (IsUp $need[$_]) })
        if (-not $down) { return $true }
        Write-Host "Chưa chạy: $($down -join ', '). Đang bật Docker..."
        if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Write-Host "Không thấy lệnh docker."; return $false }
        & docker info *> $null
        if ($LASTEXITCODE -ne 0) {
            $exe = Join-Path $env:ProgramFiles "Docker\Docker\Docker Desktop.exe"
            if (-not (Test-Path $exe)) { Write-Host "Docker chưa chạy và không thấy Docker Desktop."; return $false }
            Start-Process $exe
            for ($i = 0; $i -lt 36; $i++) { Start-Sleep -Seconds 5; & docker info *> $null; if ($LASTEXITCODE -eq 0) { break } }
            if ($LASTEXITCODE -ne 0) { Write-Host "Docker Desktop chưa sẵn sàng sau 3 phút."; return $false }
        }
        & docker compose up -d @down 2>&1 | ForEach-Object { Write-Host "$_" }
        for ($i = 0; $i -lt 24; $i++) {
            $down = @($need.Keys | Where-Object { -not (IsUp $need[$_]) })
            if (-not $down) { Write-Host "Docker: $(@($need.Keys) -join ', ') đang chạy."; return $true }
            Start-Sleep -Seconds 5
        }
        Write-Host "Vẫn chưa chạy: $($down -join ', '). Xem: docker compose ps -a"
        return $false
    } finally { $ErrorActionPreference = $old }
}
