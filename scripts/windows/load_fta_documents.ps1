# Nạp văn bản FTA trong data\docs\fta vào database và Qdrant, rồi kiểm golden set FTA. Cần Docker đang chạy Qdrant.
#   powershell -ExecutionPolicy Bypass -File .\scripts\windows\load_fta_documents.ps1          # embed bằng CPU
#   powershell -ExecutionPolicy Bypass -File .\scripts\windows\load_fta_documents.ps1 -Gpu     # cài torch bản CUDA để dùng card NVIDIA
# Văn bản là PDF, .docx, HTML hoặc .txt. Nếu có file data\docs\fta\sources.txt, mỗi dòng dạng
# tên file|link gốc  thì link đó được ghi làm nguồn trích dẫn. Chạy lại nhiều lần được.
param([string]$Repo, [switch]$Gpu)
if (-not $Repo) { $Repo = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent }
. (Join-Path $PSScriptRoot "_common.ps1")
if (-not (EnvValue "MI_INGEST_DSN")) { throw "Chưa có MI_INGEST_DSN trong .env: xem mục Logins trong docs\RUN.md." }

Write-Host "== 1. Lấy code mới, cài package và thư viện embed (FlagEmbedding, torch) ==" -ForegroundColor Cyan
Run git @("checkout", "main")
Run git @("pull", "--ff-only")
if ($Gpu) {
    Write-Host "Cài torch bản CUDA 12.4 (khoảng 2,5 GB)..."
    Run python @("-m", "pip", "install", "-q", "torch", "--index-url", "https://download.pytorch.org/whl/cu124")
}
Run python @("-m", "pip", "install", "-q", "-e", ".[embed]")
& python -c "import torch; print('torch', torch.__version__, '| GPU:', torch.cuda.is_available())"

Write-Host "== 2. Thêm cấu hình embed vào .env nếu chưa có ==" -ForegroundColor Cyan
$add = @("MI_EMBEDDER=bge-m3", "MI_EMBED_MODEL_PATH=", "MI_EMBED_MAX_TOKENS=1024", "MI_QDRANT_URL=$qUrl", "MI_QDRANT_COLLECTION=mi_chunks")
$missing = $add | Where-Object { -not (EnvValue ($_.Split("=")[0])) -and $envText -notmatch ("(?m)^\s*" + [regex]::Escape($_.Split("=")[0]) + "=") }
if ($missing) {
    Add-Content -Path $envPath -Value (@("", "# Document index") + $missing) -Encoding UTF8
    Write-Host "Đã thêm: $($missing -join ', ')"
} else { Write-Host ".env đã đủ." }

Write-Host "== 3. Migration 0010 (nếu chưa chạy) ==" -ForegroundColor Cyan
Push-Location (Join-Path $Repo "db")
try {
    if ([int](Q "SELECT count(*) FROM catalog.connector_configs c JOIN catalog.source_datasets d USING (dataset_id) WHERE d.dataset_code = 'VN_LEGAL_FTA_TEXTS'") -eq 0) {
        Run psql @("-X", "-v", "ON_ERROR_STOP=1", "-d", $db, "-f", "migrations/0010_documents.sql")
    } else { Write-Host "0010 đã chạy." }
    if ((Q "SELECT to_regclass('doc.legal_register') IS NULL") -eq "t") {
        Run psql @("-X", "-v", "ON_ERROR_STOP=1", "-d", $db, "-f", "migrations/0012_legal_validity.sql")
    } else { Write-Host "0012 đã chạy." }
    Q "SELECT 'VN_LEGAL_FTA_TEXTS được phép tải: ' || catalog.can_fetch(dataset_id) FROM catalog.source_datasets WHERE dataset_code = 'VN_LEGAL_FTA_TEXTS'" | Write-Host
} finally { Pop-Location }

Write-Host "== 4. Collection Qdrant ==" -ForegroundColor Cyan
$hasAlias = $false
try { $hasAlias = @((Invoke-RestMethod -TimeoutSec 10 -Uri "$qUrl/aliases").result.aliases | Where-Object { $_.alias_name -eq "mi_chunks" }).Count -gt 0 } catch { }
if ($hasAlias) { Write-Host "Qdrant ở $qUrl đã có collection và alias mi_chunks." }
else { Run python @("infra\qdrant_init.py") }

Write-Host "== 5. Nạp văn bản trong data\docs\fta ==" -ForegroundColor Cyan
$dir = Join-Path $Repo "data\docs\fta"
New-Item -ItemType Directory -Force -Path $dir | Out-Null
$files = @(Get-ChildItem $dir -File | Where-Object { $_.Extension -in ".pdf", ".docx", ".html", ".htm", ".txt", ".md" -and $_.Name -ne "sources.txt" })
# Bảng số liệu Hải quan/NSO không phải thông tư: bỏ qua để không lẫn vào kết quả tìm quy tắc xuất xứ
$notFta = @($files | Where-Object { $_.Name -match '^(customs|nso)_' })
if ($notFta) {
    Write-Warning ("Bỏ qua $($notFta.Count) file số liệu Hải quan/NSO để trong data\docs\fta (không phải thông tư): " + (($notFta | ForEach-Object Name) -join ', ') + ". Chuyển chúng sang data\customs\new.")
    $files = @($files | Where-Object { $_.Name -notmatch '^(customs|nso)_' })
}
if (-not $files) {
    Write-Warning "Chưa có văn bản nào trong $dir. Tải 4 thông tư quy tắc xuất xứ (EVFTA 11/2020/TT-BCT, CPTPP 03/2019/TT-BCT, RCEP 05/2022/TT-BCT, UKVFTA 02/2021/TT-BCT) vào đó rồi chạy lại."
    exit 1
}
$urls = @{}
$srcFile = Join-Path $dir "sources.txt"
if (Test-Path $srcFile) {
    foreach ($line in [IO.File]::ReadAllLines($srcFile)) {
        $parts = ($line.Trim() -replace "^[-*]\s+", "").Split("|", 2)   # cho phép dòng bắt đầu bằng "- "
        if ($parts.Count -eq 2 -and $parts[0].Trim()) { $urls[$parts[0].Trim()] = $parts[1].Trim() }
    }
}
$runArgs = @("-m", "mi.ingest.run", "--dataset", "VN_LEGAL_FTA_TEXTS")
$withUrl = ($files | Where-Object { $urls.ContainsKey($_.Name) }).Count -eq $files.Count
foreach ($f in $files) {
    $runArgs += @("--file", $f.FullName)
    # File chưa có link thì ghi nguồn theo tên file; các file khác vẫn giữ link của mình
    $runArgs += @("--source-url", $(if ($urls[$f.Name]) { $urls[$f.Name] } else { "file:" + $f.Name }))
}
if (-not $withUrl) { Write-Host ("Chưa có link trong sources.txt, nguồn ghi theo tên file: " + (($files | Where-Object { -not $urls.ContainsKey($_.Name) } | ForEach-Object Name) -join ", ")) }
& python @runArgs
$loadExit = $LASTEXITCODE

Write-Host "== 6. Embed và đưa lên Qdrant (lần đầu tải model BGE-M3 khoảng 2,3 GB) ==" -ForegroundColor Cyan
& python -m mi.docs.index
$indexExit = $LASTEXITCODE

Write-Host "== 7. Tìm thử ==" -ForegroundColor Cyan
foreach ($question in @("quy tắc xuất xứ hàng dệt may trong EVFTA", "cộng gộp xuất xứ trong RCEP", "tiêu chí xuất xứ thuần túy đối với nông sản")) {
    Write-Host "-- $question" -ForegroundColor Yellow
    & python -m mi.docs.search $question --k 3
}

Write-Host "== 8. Kết quả trong database ==" -ForegroundColor Cyan
& psql -X -d $db -c "SELECT d.title, v.version_no, v.page_count, v.injection_risk, count(c.chunk_id) AS chunks, count(c.indexed_at) AS da_index FROM doc.documents d JOIN doc.document_versions v ON v.document_id = d.document_id AND v.is_current LEFT JOIN doc.document_chunks c ON c.version_id = v.version_id JOIN catalog.source_datasets s ON s.dataset_id = d.dataset_id WHERE s.dataset_code = 'VN_LEGAL_FTA_TEXTS' GROUP BY 1, 2, 3, 4 ORDER BY 1;"
& psql -X -d $db -c "SELECT op, count(*) FILTER (WHERE processed_at IS NULL) AS dang_cho, count(*) FILTER (WHERE processed_at IS NOT NULL) AS xong, max(last_error) AS loi FROM ops.index_outbox GROUP BY op;"
& psql -X -d $db -c "SELECT DISTINCT q.reason_code, q.detail->>'file' AS file, q.detail->>'note' AS note FROM ingest.quarantine_records q JOIN ingest.ingestion_runs r USING (run_id) JOIN ingest.ingestion_jobs j USING (job_id) JOIN catalog.source_datasets d USING (dataset_id) WHERE d.dataset_code = 'VN_LEGAL_FTA_TEXTS' AND r.started_at > now() - interval '1 hour';"

if (Test-Path "src\mi\docs\legal_register.py") {
    Write-Host "== 9. Danh mục văn bản: số hiệu, ngày hiệu lực, văn bản thay thế ==" -ForegroundColor Cyan
    & python -m mi.docs.legal_register
    & psql -X -d $db -c "SELECT d.title, d.doc_number, doc.legal_status(d.doc_number, current_date) AS tinh_trang FROM doc.documents d JOIN catalog.source_datasets s ON s.dataset_id = d.dataset_id WHERE s.dataset_code = 'VN_LEGAL_FTA_TEXTS' ORDER BY 2;"
}
if ((Test-Path "evals/golden/fta_w1.yaml") -and (EnvValue "MI_GATEWAY_DSN")) {
    Write-Host "== 10. Golden set FTA: tìm từng câu, kiểm văn bản tìm được ==" -ForegroundColor Cyan
    & python -m mi.eval.golden_check --retrieval --file evals/golden/fta_w1.yaml
}

if ($loadExit -ne 0 -or $indexExit -ne 0) { Write-Warning "Có bước không đạt, xem phần in ở trên." }
else { Write-Host "Xong." -ForegroundColor Green }
