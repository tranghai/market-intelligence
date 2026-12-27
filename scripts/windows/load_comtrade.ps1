# UN Comtrade: số Việt Nam báo cáo và số đối tác báo cáo, cả xuất khẩu và nhập khẩu, cùng một danh sách mã HS.
#   powershell -ExecutionPolicy Bypass -File .\scripts\windows\load_comtrade.ps1
# Cần COMTRADE_API_KEY trong .env (bản xem trước chỉ trả 500 dòng mỗi lần). MinIO chưa chạy thì script tự bật Docker. Chạy lại nhiều lần được.
# Log: logs\load_comtrade_<ngày giờ>.txt
param([string]$Repo)
if (-not $Repo) { $Repo = Split-Path (Split-Path $PSScriptRoot -Parent) -Parent }
. (Join-Path $PSScriptRoot "_common.ps1")
StartLog "load_comtrade"

if (-not (StartServices)) { Say "DỪNG: MinIO chưa chạy. Mở Docker Desktop, chạy docker compose up -d ở thư mục repo rồi chạy lại."; exit 1 }

Say "== 1. Migration 0017 đến 0019 =="
Migrate @("0017", "0018", "0019")

if (-not (EnvValue "COMTRADE_API_KEY")) { Say "DỪNG: chưa có COMTRADE_API_KEY trong .env."; exit 1 }

Say "`n== 2. Tải và nạp hai bộ Comtrade =="
$run = 0
foreach ($d in @("UNCOMTRADE_PARTNER_MIRROR", "UNCOMTRADE_VN_REPORTED")) {
    if ((Exec "python" @("-m", "mi", "ingest", "--dataset", $d)) -ne 0) { $run = 1 }
}

# Câu SQL không dùng chữ có dấu: Windows PowerShell đổi tham số dòng lệnh sang bảng mã ANSI.
Say "`n== 3. Tổng theo nước và năm; các chương HS cộng lại được bao nhiêu % tổng =="
$null = Exec "psql" @("-X", "-P", "pager=off", "-d", $db, "-c", "SELECT d.dataset_code, rg.code AS bao_cao, pg.code AS doi_tac, t.flow_code AS chieu, extract(year FROM t.period_start)::int AS nam, round(max(t.trade_value_usd) FILTER (WHERE c.code = 'TOTAL') / 1e6, 1) AS tong_trieu_usd, count(*) FILTER (WHERE length(c.code) = 2) AS so_chuong, round(100 * sum(t.trade_value_usd) FILTER (WHERE length(c.code) = 2) / max(t.trade_value_usd) FILTER (WHERE c.code = 'TOTAL'), 1) AS chuong_pct_tong FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id) JOIN ref.classification_codes c USING (class_id) JOIN ref.geographies rg ON rg.geo_id = t.reporter_geo_id JOIN ref.geographies pg ON pg.geo_id = t.partner_geo_id WHERE d.dataset_code LIKE 'UNCOMTRADE%' AND t.is_latest AND c.system_code = 'HS2022' AND (rg.code <> 'VNM' OR pg.code = 'WLD') GROUP BY 1, 2, 3, 4, 5 ORDER BY 1, 4, 2, 5;")

Say "`n== 4. Theo nhóm hàng Hải quan (cà phê, thủy sản, dệt may) =="
$null = Exec "psql" @("-X", "-P", "pager=off", "-d", $db, "-c", "SELECT reporter AS nuoc_bao_cao, CASE flow_code WHEN 'M' THEN 'VN xuat' ELSE 'VN nhap' END AS chieu, extract(year FROM period_start)::int AS nam, group_code AS nhom, round(trade_value_usd / 1e6, 1) AS trieu_usd, codes_found || '/' || codes_expected AS so_ma FROM obs.v_comtrade_by_customs_group WHERE dataset_code = 'UNCOMTRADE_PARTNER_MIRROR' AND partner = 'VNM' AND period_start >= '2024-01-01' ORDER BY group_code, chieu, reporter, nam;")
Say "`nKết quả: $(if ($run -eq 0) { 'XONG' } else { 'CÓ LỖI, xem ở trên' })"
Say "Log: $log"
exit $run
