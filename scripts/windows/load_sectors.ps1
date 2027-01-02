# Nạp số liệu hàng hải, thương mại điện tử, F&B vào database trong .env. Cần Docker (MinIO).
#   powershell -ExecutionPolicy Bypass -File .\scripts\windows\load_sectors.ps1
# Lần đầu sẽ dừng lại hỏi duyệt nguồn. Chạy lại nhiều lần được: số nào có rồi thì giữ nguyên.
param([string]$Repo)
if (-not $Repo) { $Repo = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent }
. (Join-Path $PSScriptRoot "_common.ps1")
StartLog "load_sectors"
$figures = Join-Path $Repo "registry\sector_figures.yaml"
$sources = @(
    @("WB_WDI_SECTORS", "World Bank, 6 nước ASEAN", "https://datacatalog.worldbank.org/public-licenses"),
    @("VN_PORT_FIGURES", "Cục Hàng hải và Đường thủy Việt Nam", "https://vinamarine.gov.vn"),
    @("VN_VPA_CONTAINER_FIGURES", "Hiệp hội Cảng biển Việt Nam", "https://www.vpa.org.vn"),
    @("VN_ECOMMERCE_FIGURES", "Bộ Công Thương", "https://moit.gov.vn"),
    @("VN_NSO_RETAIL_FIGURES", "Cục Thống kê", "https://www.nso.gov.vn"),
    @("VN_METRIC_ECOM_FIGURES", "Metric, công ty dữ liệu: doanh số 4 sàn", "https://metric.vn"),
    @("VN_YOUNET_ECOM_FIGURES", "YouNet ECI, công ty dữ liệu: doanh số 4 sàn", "https://www.brandsvietnam.com/congdong/topic/bao-cao-thuong-mai-dien-tu-viet-nam-5-thuc-te-ve-tuong-lai-e-commerce-viet-nam"),
    @("VN_IPOS_FNB_FIGURES", "iPOS.vn: doanh thu và số cửa hàng F&B", "https://ipos.vn")
)
$codes = ($sources | ForEach-Object { "'" + $_[0] + "'" }) -join ","

Say "== 1. Migration 0021 đến 0025 và duyệt nguồn (database $db) ==" "Cyan"
Migrate @("0021", "0022", "0023", "0024", "0025")
if ((Q "SELECT count(*) FROM catalog.source_datasets WHERE dataset_code IN ($codes) AND license_status <> 'APPROVED'") -ne "0") {
    foreach ($s in $sources) { Say ("  {0,-26} {1}: {2}" -f $s[0], $s[1], $s[2]) }
    Say "Trừ World Bank, đây là số chép từ trang công khai, kèm câu gốc và link. Xem từng số: $figures" "Yellow"
    if ("$(Read-Host 'Đồng ý dùng các nguồn này thì gõ: duyet  (Enter: dừng, chưa nạp gì)')".Trim() -ne "duyet") {
        Say "Chưa duyệt nên chưa nạp số." "Yellow"; exit 1
    }
    $reviewer = Q "SELECT reviewed_by FROM catalog.license_reviews WHERE reviewed_by IS NOT NULL ORDER BY reviewed_at DESC LIMIT 1"
    if (-not $reviewer) { throw "Không thấy người duyệt nào trong catalog.license_reviews." }
    foreach ($s in $sources) {
        Q "SELECT catalog.approve_dataset('$($s[0])', '$reviewer', 'APPROVED', '$($s[2])', 'Duyệt ngày $(Get-Date -Format yyyy-MM-dd), trong load_sectors.ps1')" | Out-Null
    }
}

Say "== 2. Nạp số ==" "Cyan"
if (-not (StartServices)) { Say "MinIO chưa chạy." "Red"; exit 1 }
$failed = @()
if ((Exec "python" @("-m", "mi", "ingest", "--dataset", "WB_WDI_SECTORS") | Select-Object -Last 1) -ne 0) { $failed += "WB_WDI_SECTORS" }
foreach ($s in $sources | Where-Object { $_[0] -like "*_FIGURES" }) {
    if ((Exec "python" @("-m", "mi", "ingest", "--dataset", $s[0], "--file", $figures) | Select-Object -Last 1) -ne 0) { $failed += $s[0] }
}
$reports = @([IO.File]::ReadAllLines((Join-Path $Repo "registry\nso_reports.txt")) | Where-Object { $_ -like "https*" })
Say "$($reports.Count) báo cáo Cục Thống kê, cách nhau 10 giây..."
$nso = @("-m", "mi", "ingest", "--dataset", "VN_NSO_SOCIOECON_MONTHLY")
foreach ($r in $reports) { $nso += @("--url", $r) }
if ((Exec "python" $nso | Select-Object -Last 1) -ne 0) { $failed += "VN_NSO_SOCIOECON_MONTHLY" }

Say "== 3. So với số gốc ==" "Cyan"
$golden = Exec "python" @("-m", "mi", "golden-check", "--file", (Join-Path $Repo "evals\golden\sectors_w2.yaml")) | Select-Object -Last 1
$rows = Q "SELECT count(*) FROM obs.indicator_observations o JOIN catalog.source_datasets d USING (dataset_id) WHERE o.is_latest AND d.dataset_code IN ($codes, 'VN_NSO_SOCIOECON_MONTHLY')"
Say "Số liệu ba ngành trong ${db}: $rows dòng" "Green"
if ($failed) { Say "Nguồn chưa nạp được: $($failed -join ', ')" "Red" }
if ($golden -ne 0) { Say "Có phép so chưa đạt, xem ở trên." "Red" }
exit $(if ($failed -or $golden -ne 0) { 1 } else { 0 })
