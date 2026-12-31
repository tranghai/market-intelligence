# Kiểm dữ liệu trong database và Qdrant, không sửa gì: mỗi nguồn có gì, văn bản đã vào Qdrant đủ chưa, số có khớp số gốc không.
#   powershell -ExecutionPolicy Bypass -File .\scripts\windows\check_data.ps1
param([string]$Repo)
if (-not $Repo) { $Repo = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent }
. (Join-Path $PSScriptRoot "_common.ps1")
StartLog "check_data"
$results = [ordered]@{}
function Check([string]$name, [string]$exe, [string[]]$argv) {
    Say "== $name ==" "Cyan"
    $results[$name] = (Exec $exe $argv | Select-Object -Last 1) -eq 0
}
if (-not (StartServices -Qdrant)) { Say "Qdrant hoặc MinIO chưa chạy." "Red"; exit 1 }
Check "Dữ liệu từng ngành (db\checks\sectors.sql)" "psql" @("-X", "-v", "ON_ERROR_STOP=1", "-P", "pager=off", "-d", $db, "-f", "db/checks/sectors.sql")
Check "Văn bản: đĩa, database, Qdrant" "python" @("-m", "mi", "check-documents", "--folder", "data/docs/fta")
$golden = @("-m", "mi", "golden-check")
foreach ($f in "export_w1", "import_w1", "fta_w1", "sectors_w2") { $golden += @("--file", "evals/golden/$f.yaml") }
Check "Số trong database so với số gốc" "python" $golden
Say "== Tóm tắt ==" "Cyan"
foreach ($name in $results.Keys) { Say "$(if ($results[$name]) { 'ĐẠT ' } else { 'XEM LẠI ' }) $name" $(if ($results[$name]) { "Green" } else { "Yellow" }) }
Say "File log: $log"
exit $(if ($results.Values -contains $false) { 1 } else { 0 })
