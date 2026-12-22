# Sửa chỗ Qdrant cho bước văn bản FTA (22/12, bản 2).
# Hình Docker của anh cho thấy Qdrant của dự án (container qdrant-1, qdrant/qdrant:v1.12.6) mở ở cổng 6343,
# còn infra\qdrant_init.py luôn gọi localhost:6333, nơi có một Qdrant khác. Script này:
#   1. in Qdrant của dự án (cổng QDRANT_HTTP_PORT trong .env) và Qdrant ở cổng 6333, cùng các collection và alias;
#   2. sửa MI_QDRANT_URL trong .env cho cùng cổng với QDRANT_HTTP_PORT, và báo nếu Windows có biến MI_QDRANT_URL khác;
#   3. kiểm collection mi_chunks_v1 và alias mi_chunks trên Qdrant của dự án, tạo nếu thiếu;
#   4. báo collection mi_chunks_v1 rỗng mà lần chạy 19:19 lỡ tạo trên Qdrant ở cổng 6333; thêm -RemoveStray để xóa nó
#      (chỉ xóa khi nó rỗng và không có alias nào trỏ tới);
#   5. thử tìm kiếm qua đúng đường mà gateway dùng.
# Chạy ở thư mục gốc repo market-intelligence, khi Docker Desktop đang chạy:
#   powershell -ExecutionPolicy Bypass -File <đường dẫn>\fix_qdrant.ps1
#   powershell -ExecutionPolicy Bypass -File <đường dẫn>\fix_qdrant.ps1 -RemoveStray
# Draft by Claude, 2026-12-22.
param([string]$Repo = (Get-Location).Path, [switch]$RemoveStray)

$ErrorActionPreference = "Stop"
chcp 65001 > $null
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$env:PYTHONIOENCODING = "utf-8"
Set-Location $Repo
$utf8 = New-Object Text.UTF8Encoding $false
$envPath = Join-Path $Repo ".env"
if (-not (Test-Path $envPath)) { throw "Không thấy .env ở $Repo. Chạy script ở thư mục gốc repo market-intelligence." }
$envText = [IO.File]::ReadAllText($envPath)
function EnvValue([string]$name) {
    $m = [regex]::Match($envText, "(?m)^\s*$name=(.*?)\s*$")
    if ($m.Success) { return $m.Groups[1].Value.Trim('"', "'") } else { return $null }
}
$collection = "mi_chunks_v1"; $alias = "mi_chunks"
$qPort = EnvValue "QDRANT_HTTP_PORT"; if (-not $qPort) { $qPort = "6333" }
$project = "http://localhost:$qPort"
$other = "http://localhost:6333"

function Describe([string]$url) {
    $r = [ordered]@{ Url = $url; Version = $null; Collections = @(); Aliases = @{} }
    try { $r.Version = (Invoke-RestMethod -TimeoutSec 5 -Uri "$url/").version } catch { return [pscustomobject]$r }
    foreach ($c in (Invoke-RestMethod -TimeoutSec 10 -Uri "$url/collections").result.collections) {
        $info = (Invoke-RestMethod -TimeoutSec 10 -Uri "$url/collections/$($c.name)").result
        $r.Collections += [pscustomobject]@{ Name = $c.name; Points = [int64]$info.points_count
                                             Indexes = @($info.payload_schema.PSObject.Properties).Count }
    }
    try { foreach ($a in (Invoke-RestMethod -TimeoutSec 10 -Uri "$url/aliases").result.aliases) { $r.Aliases[$a.alias_name] = $a.collection_name } } catch { }
    return [pscustomobject]$r
}
function Show($d, [string]$label) {
    if (-not $d.Version) { Write-Host "$label ($($d.Url)): không trả lời"; return }
    Write-Host "$label ($($d.Url)): Qdrant $($d.Version)"
    if ($d.Collections) { $d.Collections | Format-Table -AutoSize | Out-String | Write-Host } else { Write-Host "  chưa có collection" }
    $al = ($d.Aliases.GetEnumerator() | ForEach-Object { "$($_.Key) -> $($_.Value)" }) -join ", "
    Write-Host ("  alias: " + $(if ($al) { $al } else { "không có" }))
}

Write-Host "== 1. Hai Qdrant trên máy ==" -ForegroundColor Cyan
$p = Describe $project
Show $p "Qdrant của dự án (QDRANT_HTTP_PORT=$qPort)"
if (-not $p.Version) { throw "Qdrant của dự án không trả lời ở $project. Mở Docker Desktop rồi chạy: docker compose up -d qdrant" }
$o = $null
if ($project -ne $other) { $o = Describe $other; Show $o "Qdrant khác ở cổng 6333" }

Write-Host "== 2. MI_QDRANT_URL ==" -ForegroundColor Cyan
$inFile = EnvValue "MI_QDRANT_URL"
Write-Host "Trong .env: $(if ($inFile) { $inFile } else { '(chưa có)' })"
if (-not $inFile -or $inFile.TrimEnd("/") -ne $project) {
    if ($envText -match "(?m)^\s*MI_QDRANT_URL=") { $envText = [regex]::Replace($envText, "(?m)^\s*MI_QDRANT_URL=.*$", "MI_QDRANT_URL=$project") }
    else { if (-not $envText.EndsWith("`n")) { $envText += "`r`n" }; $envText += "MI_QDRANT_URL=$project`r`n" }
    [IO.File]::WriteAllText($envPath, $envText, $utf8)
    Write-Host "Đã sửa .env: MI_QDRANT_URL=$project" -ForegroundColor Yellow
} else { Write-Host "Đúng cổng của dự án." }
foreach ($scope in "User", "Machine") {
    $w = [Environment]::GetEnvironmentVariable("MI_QDRANT_URL", $scope)
    if ($w -and $w.TrimEnd("/") -ne $project) {
        Write-Warning "Windows có biến MI_QDRANT_URL=$w (mức $scope). Biến này thắng .env khi anh chạy python bằng tay; các script của em tự đặt lại cổng đúng. Nếu không cần biến đó, anh có thể xóa nó trong System Properties > Environment Variables."
    }
}
$env:MI_QDRANT_URL = $project

Write-Host "== 3. Collection và alias trên Qdrant của dự án ==" -ForegroundColor Cyan
$ours = $p.Collections | Where-Object { $_.Name -eq $collection }
if ($ours -and $p.Aliases[$alias] -eq $collection) {
    Write-Host "$collection có $($ours.Points) điểm, $($ours.Indexes) index; alias $alias -> $collection. Không cần tạo."
    if ($ours.Indexes -lt 18) { Write-Warning "Thiếu index (cần 18). Gửi em phần in ở trên." }
} else {
    if (-not (Select-String -Path "infra\qdrant_init.py" -Pattern "MI_QDRANT_URL" -Quiet)) {
        throw "Qdrant của dự án chưa có $collection/$alias, và infra\qdrant_init.py trong main chưa đọc MI_QDRANT_URL. Merge PR 22, git pull, rồi chạy lại script này."
    }
    & python infra\qdrant_init.py
    if ($LASTEXITCODE -ne 0) { throw "python infra\qdrant_init.py lỗi" }
}

Write-Host "== 4. Collection lỡ tạo trên Qdrant ở cổng 6333 ==" -ForegroundColor Cyan
if (-not $o -or -not $o.Version) { Write-Host "Không có." }
else {
    $stray = $o.Collections | Where-Object { $_.Name -eq $collection }
    $pointed = @($o.Aliases.Values) -contains $collection
    if (-not $stray) { Write-Host "Không có $collection trên Qdrant ở cổng 6333." }
    elseif ($stray.Points -gt 0 -or $pointed) { Write-Host "$collection ở cổng 6333 có $($stray.Points) điểm hoặc có alias trỏ tới: không phải do script của em tạo, giữ nguyên." }
    elseif ($RemoveStray) {
        Invoke-RestMethod -Method Delete -TimeoutSec 30 -Uri "$other/collections/$collection" | Out-Null
        Write-Host "Đã xóa $collection rỗng ở cổng 6333." -ForegroundColor Yellow
    } else { Write-Host "$collection ở cổng 6333 rỗng, không có alias: do lần chạy 19:19 lỡ tạo. Chạy lại với -RemoveStray để xóa." -ForegroundColor Yellow }
}

Write-Host "== 5. Thử tìm kiếm qua đường gateway dùng ==" -ForegroundColor Cyan
$py = [IO.Path]::GetTempFileName() + ".py"
[IO.File]::WriteAllText($py, @'
import os
from mi.env import load_dotenv
load_dotenv(".env")
from qdrant_client import models
from mi.docs.index import qdrant_client
name = os.environ.get("MI_QDRANT_COLLECTION", "mi_chunks")
c = qdrant_client()
print("MI_QDRANT_URL:", os.environ.get("MI_QDRANT_URL"), "| collection:", name, "| exists:", c.collection_exists(name))
r = c.query_points(collection_name=name, query=[0.0] * 1024, using="dense", limit=1)
print("query_points OK, kết quả:", len(r.points), "điểm")
'@, $utf8)
try { & python $py; $smoke = $LASTEXITCODE } finally { Remove-Item $py -ErrorAction SilentlyContinue }
if ($smoke -ne 0) { throw "Thử tìm kiếm lỗi, gửi em phần in ở trên." }
Write-Host ""
Write-Host "Xong. Khi đã có bản có chữ của các thông tư trong data\docs\fta, chạy lại run_tonight.ps1." -ForegroundColor Green
