# Tải lại 7 chỉ số World Bank và in số 2022-2026.
#   powershell -ExecutionPolicy Bypass -File .\scripts\windows\load_world_bank.ps1
# Chạy lại nhiều lần được: bước nào đã xong thì bỏ qua.
param([string]$Repo)
if (-not $Repo) { $Repo = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent }
. (Join-Path $PSScriptRoot "_common.ps1")

Write-Host "== 1. Lấy code mới ==" -ForegroundColor Cyan
Run git @("checkout", "main")
Run git @("pull", "--ff-only")
Run python @("-m", "pip", "install", "-e", ".")

Write-Host "== 2. Migration 0011 (nếu chưa chạy) ==" -ForegroundColor Cyan
if ((Q "SELECT count(*) FROM ref.indicators WHERE indicator_code = 'GDP_VALUE_WDI'") -eq "0") {
    Push-Location (Join-Path $Repo "db")
    try { Run psql @("-X", "-v", "ON_ERROR_STOP=1", "-d", $db, "-f", "migrations/0011_wb_macro_indicators.sql") }
    finally { Pop-Location }
} else { Write-Host "0011 đã chạy." }

Write-Host "== 3. Tải lại World Bank (7 chỉ số) ==" -ForegroundColor Cyan
& python -m mi.ingest.run --dataset WB_WDI_TRADE_VN
$runExit = $LASTEXITCODE

Write-Host "== 4. Số trong database, 2022-2026 ==" -ForegroundColor Cyan
& psql -X -d $db -c "SELECT i.indicator_code, i.external_codes->>'WB' AS wb_code, extract(year FROM o.period_start)::int AS nam, CASE WHEN i.default_unit_code = 'PCT' THEN round(o.value, 2)::text || ' %' ELSE round(o.value / 1e9, 2)::text || ' ty USD' END AS gia_tri FROM obs.indicator_observations o JOIN ref.indicators i USING (indicator_id) JOIN catalog.source_datasets d USING (dataset_id) WHERE d.dataset_code = 'WB_WDI_TRADE_VN' AND o.is_latest AND o.period_start >= '2022-01-01' ORDER BY 1, 3;"
& psql -X -d $db -c "SELECT r.state, r.records_fetched, r.records_loaded, r.records_quarantined, r.error_code, r.finished_at FROM ingest.ingestion_runs r JOIN ingest.ingestion_jobs j USING (job_id) JOIN catalog.source_datasets d USING (dataset_id) WHERE d.dataset_code = 'WB_WDI_TRADE_VN' ORDER BY r.started_at DESC LIMIT 1;"
if ($runExit -ne 0) { Write-Warning "Lần chạy World Bank không thành công, xem phần in ở trên." }
exit $runExit
