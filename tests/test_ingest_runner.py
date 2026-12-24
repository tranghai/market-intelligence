"""End-to-end runner tests on a built database, with recorded-style API answers (no network).
Draft by Claude, 2026-12-21. Needs PGDATABASE pointing at a database built by db/build_db.sh,
run after the export loader test; skipped when psycopg or PGDATABASE is missing.
The numbers below are made up; only the response shapes follow the real APIs."""
import json
import os
import sys
import tempfile
import unittest
import urllib.error
import urllib.parse
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

try:
    import psycopg
except ImportError:  # local runs without the tools installed
    psycopg = None

from mi.connectors.contract import AccessPolicy  # noqa: E402
from mi.ingest.http import FetchFailed, PoliteFetcher, PolicyBlocked, Response  # noqa: E402
from mi.ingest.storage import LocalStore  # noqa: E402

DB_READY = psycopg is not None and bool(os.environ.get("PGDATABASE"))


def nso_page(month_word: str, n: int, year: int, x_month: str, x_ytd: str, published: str) -> str:
    """A made-up NSO report page with the same sentence shapes as the real one (numbers invented)."""
    return f"""<html><head><title>Báo cáo tình hình kinh tế – xã hội tháng {month_word} và {n} tháng năm {year}
– General Statistics Office of Vietnam</title></head><body><article>
<h1>Báo cáo tình hình kinh tế – xã hội tháng {month_word} và {n} tháng năm {year}</h1>
<p>a) Sản xuất công nghiệp</p><p>Chỉ số sản xuất tăng 5,0%.</p>
<p>b) Xuất, nhập khẩu hàng hóa <sup>[2]</sup></p>
<p>Tổng kim ngạch xuất, nhập khẩu hàng hóa tháng {month_word} đạt 90,00 tỷ USD. Tính chung {n} tháng năm {year},
tổng kim ngạch xuất, nhập khẩu hàng hóa đạt 1.000,00 tỷ USD.</p>
<p><strong>Kim ngạch xuất khẩu hàng hóa</strong>
tháng {month_word} ước đạt {x_month} tỷ USD, tăng 1,0% so với tháng trước. Tính chung {n} tháng năm {year},
kim ngạch xuất khẩu hàng hóa đạt {x_ytd} tỷ USD, tăng 10,0% so với cùng kỳ năm trước. Trong đó, khu vực kinh tế
trong nước đạt 100,00 tỷ USD, tăng 5,0%; khu vực có vốn đầu tư nước ngoài (kể cả dầu thô) đạt 400,50 tỷ USD.</p>
<p><strong>Kim ngạch nhập khẩu hàng hóa</strong>
tháng {month_word} đạt 44,00 tỷ USD. Tính chung {n} tháng năm {year}, kim ngạch nhập khẩu hàng hóa đạt
480,25 tỷ USD, trong đó khu vực kinh tế trong nước đạt 130,00 tỷ USD; khu vực có vốn đầu tư nước ngoài đạt
350,25 tỷ USD.</p>
<p>Về thị trường xuất, nhập khẩu hàng hóa {n} tháng năm {year}, Hoa Kỳ là thị trường xuất khẩu lớn nhất
của Việt Nam với kim ngạch đạt 150,00 tỷ USD. Trung Quốc là thị trường nhập khẩu lớn nhất của Việt Nam
với kim ngạch đạt 200,00 tỷ USD. Xứ Sở là thị trường nhập khẩu lớn nhất thứ hai đạt 1,00 tỷ USD.</p>
<p>c) Chỉ số giá tiêu dùng</p><p>CPI tăng 0,1%.</p>
</article><div class="date-of-issue">Ngày đăng: <span>{published}</span></div></body></html>"""


NSO_LISTING = """<html><body>
<a href="https://www.nso.gov.vn/bai-top/2026/12/report-11/">Báo cáo tình hình kinh tế – xã hội tháng Mười Một
và 11 tháng năm 2026</a>
<a href="https://www.nso.gov.vn/bai-top/2026/11/report-10/">Báo cáo tình hình kinh tế – xã hội tháng Mười
và 10 tháng năm 2026</a>
<a href="https://www.nso.gov.vn/tin-tuc-thong-ke/2026/10/report-9/">Báo cáo tình hình kinh tế – xã hội quý III
và 9 tháng năm 2026</a>
<a href="https://www.nso.gov.vn/other/">Một số nét chính</a>
</body></html>"""


class FakeApis:
    """Answers World Bank and Comtrade URLs like the real services, from small made-up tables."""

    def __init__(self):
        self.wb = {"TX.VAL.MRCH.CD.WT": {"2023": 354e9, "2024": 405e9, "2022": None},
                   "TM.VAL.MRCH.CD.WT": {"2023": 326e9, "2024": 380e9},
                   "NE.EXP.GNFS.CD": {"2023": 376e9, "2024": 432e9},
                   "NE.EXP.GNFS.ZS": {"2023": 86.7, "2024": 90.6019837512943},   # the API sends more decimals than the column keeps
                   "NE.EXP.GNFS.KD.ZG": {"2023": -2.5, "2024": 14.3},   # growth may be negative
                   "NY.GDP.MKTP.CD": {"2023": 434e9, "2024": 476e9},
                   "BX.KLT.DINV.CD.WD": {"2023": 18.5e9, "2024": 20.2e9}}
        self.wb_country = "VNM"
        self.comtrade_iso_off = False
        self.nso_nov_export = "65,32"
        self.comtrade_only_unknown = False
        self.calls: list[tuple[str, dict]] = []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, headers))
        u = urllib.parse.urlsplit(url)
        if u.path == "/robots.txt":
            raise FetchFailed(url, 404, "not found")
        q = dict(urllib.parse.parse_qsl(u.query))
        if u.hostname == "api.worldbank.org":
            code = u.path.rsplit("/", 1)[-1]
            rows = [{"indicator": {"id": code, "value": code}, "country": {"id": "VN", "value": "Viet Nam"},
                     "countryiso3code": self.wb_country, "date": y, "value": v, "unit": "", "obs_status": "",
                     "decimal": 0} for y, v in self.wb[code].items()]
            meta = {"page": 1, "pages": 1, "per_page": 1000, "lastupdated": "2026-12-16", "total": len(rows)}
            return Response(url, 200, json.dumps([meta, rows]).encode(), {})
        if u.hostname == "www.nso.gov.vn":
            if u.path.startswith("/tag/"):
                return Response(url, 200, NSO_LISTING.encode(), {})
            pages = {"/bai-top/2026/12/report-11/": ("Mười Một", 11, self.nso_nov_export, "564,68", "03/12/2026"),
                     "/bai-top/2026/11/report-10/": ("Mười", 10, "64,67", "499,36", "06/11/2026")}
            if u.path in pages:
                return Response(url, 200, nso_page(*pages[u.path][:2], 2026, *pages[u.path][2:]).encode(), {})
        if u.hostname == "comtradeapi.un.org":
            period = q["period"]
            data = []
            for rep_code, rep_iso in (("842", "USA"), ("276", "DEU"), ("999", None)):
                for cmd in q["cmdCode"].split(","):
                    data.append({"reporterCode": int(rep_code), "reporterISO": rep_iso, "partnerCode": 704,
                                 "partnerISO": "VNM", "flowCode": q["flowCode"], "cmdCode": cmd, "period": period,
                                 "primaryValue": 1000000.0 + int(period) + len(cmd), "netWgt": 5000.0,
                                 "customsCode": "C00", "motCode": 0, "partner2Code": 0})
            # A breakdown row that must be ignored (not the C00 total).
            data.append({**data[0], "customsCode": "C01", "primaryValue": 1.0})
            if q.get("includeDesc") != "true":   # like the real API: no ISO codes without descriptions
                for d in data:
                    d["reporterISO"] = d["partnerISO"] = None
            if self.comtrade_iso_off:            # ISO fields missing anyway: the connector maps M49 codes
                for d in data:
                    d["reporterISO"] = d["partnerISO"] = None
            if self.comtrade_only_unknown:
                data = [d for d in data if d["reporterCode"] == 999]
            return Response(url, 200, json.dumps({"elements": len(data), "count": len(data), "data": data}).encode(), {})
        raise FetchFailed(url, 404, "unexpected url in test")


class PoliteFetcherTest(unittest.TestCase):
    def policy(self, **kw):
        return AccessPolicy(allow_domains=("api.worldbank.org",), respect_robots=False, min_interval_s=0, **kw)

    def test_blocks_other_domains_and_http(self):
        f = PoliteFetcher(self.policy(), transport=FakeApis(), sleep=lambda s: None)
        with self.assertRaises(PolicyBlocked):
            f.get("https://example.com/x")
        with self.assertRaises(PolicyBlocked):
            f.get("http://api.worldbank.org/v2/x")

    def test_daily_quota(self):
        f = PoliteFetcher(self.policy(daily_quota=1), transport=FakeApis(), used_today=1, sleep=lambda s: None)
        with self.assertRaises(PolicyBlocked):
            f.get("https://api.worldbank.org/v2/country/VNM/indicator/TX.VAL.MRCH.CD.WT?format=json")

    def test_retries_429(self):
        calls = []

        def flaky(url, headers, timeout):
            calls.append(url)
            if len(calls) == 1:
                raise FetchFailed(url, 429, "slow down")
            return Response(url, 200, b"[]", {})

        f = PoliteFetcher(self.policy(), transport=flaky, sleep=lambda s: None)
        self.assertEqual(f.get("https://api.worldbank.org/v2/x").status, 200)
        self.assertEqual(len(calls), 2)


class ComtradeParseTest(unittest.TestCase):
    def parse(self, rows):
        from datetime import date, datetime, timezone
        from mi.connectors.comtrade import PreviewConnector
        from mi.connectors.contract import RawRecord, Release
        rec = RawRecord(source_url="https://comtradeapi.un.org/x", fetched_at=datetime.now(timezone.utc),
                        content_type="application/json", payload=json.dumps({"data": rows}).encode(),
                        file_name="x.json", http_status=200, release=Release(date.today(), "2023"),
                        meta={"period": 2023, "preview": True, "max_records": 500})
        return PreviewConnector().parse(rec)

    def row(self, **kw):
        base = {"reporterCode": 704, "reporterISO": None, "partnerCode": 699, "partnerISO": None,
                "flowCode": "X", "cmdCode": "0901", "period": "2023", "primaryValue": 10.0,
                "customsCode": "C00", "motCode": 0, "partner2Code": 0}
        return {**base, **kw}

    def test_numeric_codes_map_to_iso(self):
        b = self.parse([self.row(), self.row(partnerCode=0), self.row(partnerCode=490),
                        self.row(partnerISO="S19", partnerCode=490), self.row(partnerCode=999)])
        self.assertEqual([t.partner for t in b.trades],
                         [("ISO3166", "IND"), ("MI_AGG", "WLD"), ("ISO3166", "TWN"), ("ISO3166", "TWN")])
        self.assertEqual({t.reporter for t in b.trades}, {("ISO3166", "VNM")})
        self.assertEqual([x["reason"] for x in b.skipped], ["missing_iso"])

    def test_iso_field_wins(self):
        b = self.parse([self.row(reporterISO="VNM", partnerISO="USA", partnerCode=842)])
        self.assertEqual(b.trades[0].partner, ("ISO3166", "USA"))


class NsoParseTest(unittest.TestCase):
    def test_titles(self):
        from mi.connectors.nso import period_of_title
        cases = {"Báo cáo tình hình kinh tế – xã hội tháng Mười Một và 11 tháng năm 2026": (2026, 11),
                 "Báo cáo tình hình kinh tế – xã hội quý III và 9 tháng năm 2026": (2026, 9),
                 "Báo cáo tình hình kinh tế – xã hội Quý II và sáu tháng đầu năm 2026": (2026, 6),
                 "Báo cáo tình hình kinh tế – xã hội quý I năm 2026": (2026, 3),
                 "Báo cáo tình hình kinh tế – xã hội tháng Hai năm 2026": (2026, 2),
                 "Báo cáo tình hình kinh tế – xã hội quý IV và năm 2026": (2026, 12),
                 "Một số nét chính tình hình kinh tế": None}
        for title, want in cases.items():
            self.assertEqual(period_of_title(title), want, title)

    def test_listing_keeps_reports_only(self):
        from mi.connectors.nso import report_links
        self.assertEqual([u.rsplit("/", 2)[-2] for u, _ in report_links(NSO_LISTING)],
                         ["report-11", "report-10", "report-9"])

    def test_figures_and_quotes(self):
        from decimal import Decimal
        from mi.connectors.nso import parse_report, published_on
        page = nso_page("Mười Một", 11, 2026, "65,32", "1.564,68", "03/12/2026")
        self.assertEqual(str(published_on(page)), "2026-12-03")
        points, skipped = parse_report(page, year=2026, month=11)
        got = {(p.flow_code, p.partner[1], json.dumps(p.dimensions, sort_keys=True)): p.value_usd for p in points}
        b = lambda v: Decimal(v) * 1_000_000_000
        self.assertEqual(got, {
            ("X", "WLD", "{}"): b("65.32"),
            ("X", "WLD", '{"ytd_months": 11}'): b("1564.68"),
            ("X", "WLD", '{"ownership": "domestic", "ytd_months": 11}'): b("100.00"),
            ("X", "WLD", '{"ownership": "fdi", "ytd_months": 11}'): b("400.50"),
            ("M", "WLD", "{}"): b("44.00"),
            ("M", "WLD", '{"ytd_months": 11}'): b("480.25"),
            ("M", "WLD", '{"ownership": "domestic", "ytd_months": 11}'): b("130.00"),
            ("M", "WLD", '{"ownership": "fdi", "ytd_months": 11}'): b("350.25"),
            ("X", "USA", '{"ytd_months": 11}'): b("150.00"),
            ("M", "CHN", '{"ytd_months": 11}'): b("200.00"),
        })
        self.assertEqual(skipped, [])
        for p in points:
            self.assertTrue(p.is_preliminary)
            self.assertLessEqual(len(p.locator["quote"]), 300)
            self.assertIn(f"{p.value_usd / 1_000_000_000:.2f}".replace(".", ","), p.locator["quote"].replace(".", ""))
        ytd = [p for p in points if p.dimensions.get("ytd_months")]
        self.assertTrue(all(str(p.period_start) == "2026-01-01" and str(p.period_end) == "2026-11-30" for p in ytd))

    def test_short_subheadings(self):
        """Some months head the paragraphs "Xuất khẩu hàng hóa" instead of "Kim ngạch xuất khẩu hàng hóa"."""
        from mi.connectors.nso import parse_report
        page = nso_page("Mười", 10, 2026, "64,67", "499,24", "03/11/2026")
        page = page.replace("<strong>Kim ngạch xuất khẩu hàng hóa</strong>", "<strong>Xuất khẩu hàng hóa</strong></p><p>")
        page = page.replace("<strong>Kim ngạch nhập khẩu hàng hóa</strong>", "<strong>Nhập khẩu hàng hóa</strong></p><p>")
        points, skipped = parse_report(page, year=2026, month=10)
        self.assertEqual((len(points), skipped), (10, []))
        month_x = [p for p in points if p.flow_code == "X" and p.dimensions == {}][0]
        self.assertEqual(str(month_x.value_usd), "64670000000.00")

    def test_missing_section_is_reported(self):
        from mi.connectors.nso import parse_report
        points, skipped = parse_report("<article><p>a) Công nghiệp</p></article>", year=2026, month=11)
        self.assertEqual((points, skipped), ([], [{"reason": "trade_section_not_found"}]))

    @unittest.skipUnless(os.environ.get("MI_SAMPLES_DIR"), "real sample files are kept outside the repo")
    def test_real_november_2026_report(self):
        from mi.connectors.nso import parse_report
        page = (Path(os.environ["MI_SAMPLES_DIR"]) / "nso_ktxh_T11-2026.html").read_text(encoding="utf-8")
        points, skipped = parse_report(page, year=2026, month=11)
        self.assertEqual((len(points), skipped), (10, []))
        x_ytd = [p for p in points if p.flow_code == "X" and p.dimensions == {"ytd_months": 11}][0]
        self.assertEqual(str(x_ytd.value_usd), "564680000000.00")


# --- Customs PDF tables: made-up pages, as the word positions pdfplumber gives -----------------
COL_END = {"m_qty": 362.0, "m_val": 434.0, "ytd_qty": 491.0, "ytd_val": 567.0}


def _w(text, x0, top):
    return {"text": text, "x0": float(x0), "x1": float(x0) + 5.5 * len(text), "top": float(top)}


def _right(text, x1, top):
    return {"text": text, "x0": float(x1) - 5.5 * len(text), "x1": float(x1), "top": float(top)}


def _label(text, top, x0=65.0):
    out = []
    for part in text.split(" "):
        out.append(_w(part, x0, top))
        x0 += 5.5 * len(part) + 3
    return out


def customs_page(form, status, period_lines, rows, printed=None):
    """One page of a 4-column Customs table (013.K or 020.T layout). rows: (label, unit, {column: number})."""
    words = [_w(f"Biểu", 453, 20), _w("số", 479, 20), _w(f"{form}/BCB-TC", 493, 20),
             *_label(status, 34, 507)]
    top = 50
    for line in period_lines:
        words += _label(line, top, 200)
        top += 14
    words += _label("Nước/Mặt hàng chủ yếu", top, 110) + [_w("ĐVT", 282, top)]
    top += 14
    words += [_right("Lượng", 353, top), _w("Trị", 370, top), _w("giá", 387, top - 0.2), _right("(USD)", 432, top),
              _right("Lượng", 481, top), _w("Trị", 502, top), _w("giá", 518, top), _right("(USD)", 564, top)]
    for label, unit, cells in rows:
        top += 13
        words += _label(label, top, 61 if unit is None else 65)
        if unit:
            words.append(_w(unit, 282, top))
        words += [_right(v, COL_END[k], top) for k, v in cells.items()]
    if printed:
        words += _label(f"Ngày in: {printed}", top + 30, 430)
    return words


T020_2025 = [
    ("HOA KỲ", None, {"m_val": "14.390.266.022", "ytd_val": "153.134.552.560"}),
    ("Hàng thủy sản", "USD", {"m_val": "123.930.976", "ytd_val": "1.908.335.739"}),
    ("Cà phê", "Tấn", {"m_qty": "15.899", "m_val": "73.836.586", "ytd_qty": "95.347", "ytd_val": "506.684.535"}),
    ("Hàng hóa khác", "USD", {"m_val": "14.192.498.460", "ytd_val": "150.719.532.286"}),
    ("TIỂU VƯƠNG QUỐC", None, {"m_val": "40.000.000", "ytd_val": "525.079.526"}),
    ("ARẬP THỐNG NHẤT", None, {}),
    ("Giày dép các loại", "USD", {"ytd_val": "25.079.526"}),
    ("Hàng hóa khác", "USD", {"m_val": "40.000.000", "ytd_val": "500.000.000"}),
    ("XỨ SỞ", None, {"ytd_val": "1.000"}),
    ("Hàng hóa khác", "USD", {"ytd_val": "1.000"}),
]

T013_2026 = [
    ("TỔNG TRỊ GIÁ", "USD", {"m_val": "20.349.079.979", "ytd_val": "96.813.368.870"}),
    ("Trong đó: Doanh nghiệp có vốn đầu tư", "USD", {"m_val": "16.390.975.910", "ytd_val": "76.682.258.756"}),
    ("trực tiếp nước ngoài", "", {}),
    ("1 Hàng thủy sản", "USD", {"m_val": "401.014.120", "ytd_val": "2.118.480.958"}),
    ("2 Gỗ và sản phẩm gỗ", "USD", {"m_val": "548.069.233", "ytd_val": "3.139.234.333"}),
    ("- Sản phẩm gỗ", "USD", {"m_val": "361.856.311", "ytd_val": "2.024.914.019"}),
    ("3 Hàng hóa khác", "USD", {"m_val": "19.399.996.626", "ytd_val": "91.555.653.579"}),
]


def t020(status="Chính thức", year=2025, rows=T020_2025, printed="18/05/2026"):
    return [customs_page("020.T", status, [f"Tháng 12 năm {year}"], rows, printed)]


def t013(rows=T013_2026):
    return [customs_page("013.K", "Sơ bộ", ["Kỳ 1 tháng 3 năm 2026", "Từ ngày 01/03/2026 đến hết ngày 15/03/2026"],
                         rows, "18/03/2026")]


def t016():
    """The published import table of February 2025, all 54 groups, printed in the 8-column layout of 016.T."""
    path = Path(__file__).parent / "fixtures" / "customs_016T_2025-02.txt"
    ends = {"m_qty": 480, "m_val": 552, "mom_qty": 585, "mom_val": 620, "ytd_qty": 675, "ytd_val": 750,
            "yoy_qty": 785, "yoy_val": 820}
    words = [_w("Biểu", 453, 20), _w("số", 479, 20), _w("016.T/BCB-TC", 493, 20), *_label("Sơ bộ", 34, 507),
             *_label("Tháng 2 năm 2025", 50, 200), _w("ĐVT", 410, 64)]
    for i, x in enumerate(ends.values()):
        words += [_right("Lượng", x, 78)] if i % 2 == 0 else [_right("Trị", x - 17, 78), _right("giá", x, 78)]
    top = 78
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            continue
        no, label, unit, *nums = line.split("|")
        top += 13
        words += _label(f"{no} {label}".strip(), top) + [_w(unit, 410, top)]
        words += [_right(v, ends[k], top) for k, v in zip(("m_qty", "m_val", "ytd_qty", "ytd_val"), nums) if v]
        words.append(_right("8,6", ends["mom_val"], top))
    return [words + _label("Ngày in: 04/03/2025", top + 30, 430)]


T021 = [
    ("QUATA", None, {"m_val": "100.000.000", "ytd_val": "300.000.000"}),
    ("Khí đốt hóa lỏng", "Tấn", {"m_qty": "150.000", "m_val": "90.000.000", "ytd_qty": "450.000", "ytd_val": "270.000.000"}),
    ("Hàng hóa khác", "USD", {"m_val": "10.000.000", "ytd_val": "30.000.000"}),
    ("THÁI LAN", None, {"m_val": "260.000.000", "ytd_val": "520.000.000"}),
    ("Ô tô nguyên chiếc các loại", "Chiếc", {"m_qty": "7.731", "m_val": "155.848.571", "ytd_qty": "16.084", "ytd_val": "313.267.271"}),
    ("Hàng hóa khác", "USD", {"m_val": "104.151.429", "ytd_val": "206.732.729"}),
]


def t021(status="Sơ bộ", rows=T021):
    return [customs_page("021.T", status, ["Tháng 2 năm 2025"], rows, "10/03/2025")]


class CustomsParseTest(unittest.TestCase):
    def test_import_month_table(self):
        from mi.connectors.customs import check_sums, parse_tables, to_points
        t = parse_tables(t016())
        self.assertEqual((t.form, t.year, t.month, len([r for r in t.rows if r.kind == "group"])), ("016.T", 2025, 2, 54))
        points, skipped = to_points(t)
        self.assertEqual((skipped, check_sums(t)), ([], []))        # every group known, and they add up exactly
        self.assertEqual((len(points), {p.flow_code for p in points}), (112, {"M"}))
        by = {(p.commodity[1], p.period_start.month, p.dimensions.get("ytd_months"), p.dimensions.get("ownership")): p
              for p in points}
        cars = by[("CARS", 2, None, None)]
        self.assertEqual((cars.quantity, cars.quantity_unit, cars.net_weight_kg, cars.value_usd),
                         (17671, "COUNT", None, 377623242))
        maize = by[("MAIZE", 1, 2, None)]
        self.assertEqual((maize.net_weight_kg, maize.quantity, maize.value_usd), (1479367000, None, 373733777))
        self.assertEqual(by[("TOTAL", 2, None, "fdi")].value_usd, 20785119432)

    def test_import_country_table(self):
        from mi.connectors.customs import check_sums, parse_tables, to_points
        t = parse_tables(t021())
        points, skipped = to_points(t)
        self.assertEqual((skipped, check_sums(t), len(points)), ([], [], 12))
        self.assertEqual({(p.partner[1], p.flow_code) for p in points}, {("QAT", "M"), ("THA", "M")})

    def test_change_of_more_than_1000_percent(self):
        """Printed as "3214 1753" behind the figures: not part of the unit, so the weight is kept."""
        from mi.connectors.customs import parse_tables, to_points
        extra = {"Hàng hóa khác": " 3229", "Khí đốt hóa lỏng": " 3214 1753"}
        rows = [(a, u and u + extra.get(a, ""), v) for a, u, v in T021]
        t = parse_tables(t021(rows=rows))
        self.assertEqual({r.unit for r in t.rows if r.kind == "group"}, {"USD", "Tấn", "Chiếc"})
        points, skipped = to_points(t)
        self.assertEqual(skipped, [])
        self.assertEqual([p.net_weight_kg for p in points if p.commodity[1] == "LPG"], [150000000, 450000000])

    def test_half_month_imports(self):
        """014.K has the layout of 013.K."""
        from mi.connectors.customs import parse_tables, to_points
        page = customs_page("014.K", "Sơ bộ", ["Kỳ 1 tháng 3 năm 2026", "Từ ngày 01/03/2026 đến hết ngày 15/03/2026"],
                            [("TỔNG TRỊ GIÁ", "USD", {"m_val": "100", "ytd_val": "900"}),
                             ("1 Ngô", "Tấn", {"m_qty": "7", "m_val": "100", "ytd_qty": "60", "ytd_val": "900"})], "18/03/2026")
        points, skipped = to_points(parse_tables([page]))
        self.assertEqual((skipped, {(p.flow_code, p.frequency) for p in points}, len(points)), ([], {("M", "H")}, 4))

    def test_new_import_subitem_is_reported_only(self):
        from mi.connectors.customs import parse_tables, to_points
        rows = T021 + [("- Ô tô chở hàng lạ", "Chiếc", {"m_val": "1"}), ("Nhóm lạ", "USD", {"m_val": "1"})]
        _, skipped = to_points(parse_tables(t021(rows=rows)))
        self.assertEqual([s["reason"] for s in skipped], ["unknown_subitem", "unknown_group"])

    def test_country_table(self):
        from mi.connectors.customs import check_sums, parse_tables, to_points
        t = parse_tables(t020())
        self.assertEqual((t.form, t.preliminary, t.year, t.month, str(t.printed_on)), ("020.T", False, 2025, 12, "2026-05-18"))
        uae = [r for r in t.rows if r.kind == "country"][1]
        self.assertEqual(uae.label, "TIỂU VƯƠNG QUỐC ARẬP THỐNG NHẤT")
        shoes = [r for r in t.rows if r.label == "Giày dép các loại"][0]
        self.assertEqual((shoes.country, shoes.cells), (uae.label, {"ytd_val": "25.079.526"}))   # empty month cell
        points, skipped = to_points(t)
        self.assertEqual(skipped, [{"reason": "unknown_country", "country": "XỨ SỞ", "rows": 2}])
        coffee = [p for p in points if p.commodity == ("VN_CUSTOMS_GOODS", "COFFEE") and p.frequency == "Y"][0]
        self.assertEqual((coffee.partner, str(coffee.value_usd), str(coffee.net_weight_kg), coffee.dimensions,
                          str(coffee.period_start), str(coffee.period_end), coffee.is_preliminary),
                         (("ISO3166", "USA"), "506684535", "95347000", {}, "2025-01-01", "2025-12-31", False))
        self.assertIn("HOA KỲ | Cà phê | Tấn | 15.899 | 73.836.586 | 95.347 | 506.684.535", coffee.locator["quote"])
        month = [p for p in points if p.commodity == ("VN_CUSTOMS_GOODS", "COFFEE") and p.frequency == "M"][0]
        self.assertEqual((str(month.period_start), str(month.value_usd)), ("2025-12-01", "73836586"))
        self.assertEqual(len(points), 13)
        self.assertEqual(check_sums(t), [])

    def test_half_month_table(self):
        from mi.connectors.customs import parse_tables, to_points
        t = parse_tables(t013())
        self.assertEqual((t.form, t.half, str(t.period_from), str(t.period_to)), ("013.K", 1, "2026-03-01", "2026-03-15"))
        points, skipped = to_points(t)
        self.assertEqual(skipped, [])
        fdi = [p for p in points if p.dimensions.get("ownership") == "fdi" and "ytd_to" in p.dimensions][0]
        self.assertEqual((fdi.commodity, fdi.frequency, str(fdi.value_usd), fdi.dimensions),
                         (("HS2022", "TOTAL"), "H", "76682258756", {"ownership": "fdi", "ytd_to": "2026-03-15"}))
        wood = [p for p in points if p.commodity == ("VN_CUSTOMS_GOODS", "WOOD_PRODUCTS") and not p.dimensions][0]
        self.assertEqual((str(wood.period_start), str(wood.period_end), wood.reference_period),
                         ("2026-03-01", "2026-03-15", "2026-03-H1"))

    def test_unknown_group_is_reported(self):
        from mi.connectors.customs import parse_tables, to_points
        rows = T013_2026 + [("4 Hàng mới lạ", "USD", {"m_val": "1", "ytd_val": "2"})]
        _, skipped = to_points(parse_tables(t013(rows)))
        self.assertEqual([s["reason"] for s in skipped], ["unknown_group"])

    def test_names_match_migration(self):
        """Every code and country the connector can write is created by migration 0009 or 0017."""
        from mi.connectors.customs import COUNTRIES, GROUPS
        folder = Path(__file__).resolve().parents[1] / "db" / "migrations"
        sql = "".join((folder / f).read_text(encoding="utf-8")
                      for f in ("0009_customs_pdf_tables.sql", "0017_customs_imports.sql"))
        for code in set(GROUPS.values()) | set(COUNTRIES.values()):
            self.assertIn(f"('{code}',", sql, code)

    @unittest.skipUnless(os.environ.get("MI_SAMPLES_DIR"), "real sample files are kept outside the repo")
    def test_real_tables(self):
        from mi.connectors.customs import check_sums, parse_tables, pdf_words, to_points
        d = Path(os.environ["MI_SAMPLES_DIR"])
        want = {"customs_013K_xuat_ky1_T2-2026.pdf": ("013.K", 106), "customs_013K_xuat_ky1_T3-2026.pdf": ("013.K", 120),
                "customs_015T_xuat_thang_T4-2026.pdf": ("015.T", 112),
                "customs_020T_xuat_thitruong_T12-2023_sobo.pdf": ("020.T", 2701),
                "customs_020T_xuat_thitruong_T12-2025_chinhthuc.pdf": ("020.T", 2769)}
        for name, (form, n) in want.items():
            t = parse_tables(pdf_words((d / name).read_bytes()))
            points, skipped = to_points(t)
            self.assertEqual((t.form, len(points), skipped), (form, n, []), name)
            # Customs rounds each cell, so groups may miss their total by a few dollars, never more.
            self.assertTrue(all(abs(int(c["total"]) - int(c["sum"])) <= 5 for c in check_sums(t)), name)
        t = parse_tables(pdf_words((d / "customs_015T_xuat_thang_T4-2026.pdf").read_bytes()))
        coffee = [p for p in to_points(t)[0] if p.commodity[1] == "COFFEE" and p.dimensions == {"ytd_months": 4}][0]
        self.assertEqual((str(coffee.value_usd), str(coffee.net_weight_kg)), ("3578105898", "782017000"))


class RobotsNetworkErrorTest(unittest.TestCase):
    def fetcher(self, failures):
        calls = []

        def transport(url, headers, timeout):
            calls.append(url)
            if len(calls) <= failures:
                raise urllib.error.URLError("getaddrinfo failed")
            return Response(url, 200, b"User-agent: *\nAllow: /", {})

        f = PoliteFetcher(AccessPolicy(allow_domains=("www.nso.gov.vn",), respect_robots=True, min_interval_s=0),
                          transport=transport)
        f.sleep = lambda s: None
        return f, calls

    def test_retries_then_goes_on(self):
        f, calls = self.fetcher(2)
        self.assertEqual(f.get("https://www.nso.gov.vn/a").status, 200)
        self.assertEqual(len(calls), 4)

    def test_no_network_is_a_fetch_failure(self):
        f, calls = self.fetcher(99)
        with self.assertRaises(FetchFailed):
            f.get("https://www.nso.gov.vn/a")
        self.assertTrue(all(c.endswith("/robots.txt") for c in calls))


@unittest.skipUnless(DB_READY, "needs psycopg and PGDATABASE (a built database)")
class RunnerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from mi.ingest.runner import run_dataset
        cls.run_dataset = staticmethod(run_dataset)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.store = LocalStore(cls.tmp.name)
        cls.apis = FakeApis()
        cls.admin = psycopg.connect()           # table owner: approves datasets in setup
        cls.conn = psycopg.connect()
        cls.conn.execute("SET ROLE mi_ingest")  # the runner works with ingest rights only
        cls.conn.commit()

    @classmethod
    def tearDownClass(cls):
        cls.conn.close()
        cls.admin.close()
        cls.tmp.cleanup()

    def approve(self, code):
        a = self.admin
        a.execute("INSERT INTO core.app_users (email, display_name) VALUES ('ingest-test@example.invalid', 'test') "
                  "ON CONFLICT (email) DO NOTHING")
        a.execute("""SELECT catalog.approve_dataset(%s, (SELECT user_id FROM core.app_users
                     WHERE email = 'ingest-test@example.invalid'), 'APPROVED', 'https://example.invalid/terms', 'test')""",
                  (code,))
        a.commit()

    def go(self, code):
        return self.run_dataset(self.conn, code, self.store, transport=self.apis, sleep=lambda s: None)

    def q(self, sql, *args):
        row = self.admin.execute(sql, args).fetchone()
        self.admin.commit()
        return row[0]

    def test_1_refuses_unapproved(self):
        s = self.go("WB_WDI_TRADE_VN")
        self.assertEqual(s.state, "FAILED")
        self.assertIn("NOT_APPROVED", s.error)
        self.assertEqual(self.apis.calls, [])

    def test_2_worldbank_loads(self):
        self.approve("WB_WDI_TRADE_VN")
        s = self.go("WB_WDI_TRADE_VN")
        self.assertEqual(s.state, "SUCCEEDED", s)
        self.assertEqual((s.rows_new, s.rows_revised, s.raw_new), (14, 0, 7))
        self.assertEqual(self.q("""SELECT count(*) FROM obs.indicator_observations o JOIN catalog.source_datasets d
                                   USING (dataset_id) WHERE d.dataset_code = 'WB_WDI_TRADE_VN' AND o.is_latest"""), 14)
        self.assertEqual(self.q("""SELECT o.value FROM obs.indicator_observations o JOIN ref.indicators i USING (indicator_id)
                                   WHERE i.indicator_code = 'EXPORT_GS_GROWTH_WDI' AND o.period_start = '2023-01-01'
                                     AND o.is_latest"""), -2.5)
        keys = self.admin.execute("""SELECT object_key FROM ingest.raw_assets a JOIN catalog.source_datasets d
                                     USING (dataset_id) WHERE d.dataset_code = 'WB_WDI_TRADE_VN'""").fetchall()
        self.admin.commit()
        self.assertEqual(len(keys), 7)
        for (k,) in keys:
            self.assertTrue(self.store.exists(k), k)
        self.assertTrue(all(c["outcome"] == "pass" for c in s.checks), s.checks)
        self.assertEqual(self.without_evidence("WB_WDI_TRADE_VN"), 0)

    def without_evidence(self, code):
        return self.q("""SELECT count(*) FROM (
            SELECT flow_id AS id, dataset_id FROM obs.trade_flows WHERE is_latest
            UNION ALL SELECT observation_id, dataset_id FROM obs.indicator_observations WHERE is_latest) n
            JOIN catalog.source_datasets d USING (dataset_id)
            WHERE d.dataset_code = %s AND NOT EXISTS
              (SELECT 1 FROM evidence.evidence_items e WHERE e.target_id = n.id)""", code)

    def test_3_rerun_changes_nothing(self):
        s = self.go("WB_WDI_TRADE_VN")
        self.assertEqual((s.state, s.rows_new, s.rows_revised, s.rows_unchanged, s.raw_new),
                         ("SUCCEEDED", 0, 0, 14, 0))
        self.assertEqual(self.q("SELECT count(*) FROM evidence.evidence_items WHERE kind = 'observation'"), 14)

    def test_4_changed_value_is_a_revision(self):
        self.apis.wb["TX.VAL.MRCH.CD.WT"]["2024"] = 406e9
        s = self.go("WB_WDI_TRADE_VN")
        self.assertEqual((s.state, s.rows_new, s.rows_revised), ("SUCCEEDED", 0, 1))
        self.assertEqual(self.q("""SELECT max(revision_no) FROM obs.indicator_observations o
                                   JOIN catalog.source_datasets d USING (dataset_id)
                                   WHERE d.dataset_code = 'WB_WDI_TRADE_VN' AND o.period_start = '2024-01-01'
                                     AND o.is_latest"""), 1)
        self.assertEqual(self.q("SELECT count(*) FROM obs.v_latest_conflicts"), 0)

    def test_5_dq_fail_rolls_back(self):
        self.apis.wb_country = "USA"                     # breaks the single_country rule
        self.apis.wb["TX.VAL.MRCH.CD.WT"]["2024"] = 407e9
        before = self.q("SELECT count(*) FROM obs.indicator_observations")
        s = self.go("WB_WDI_TRADE_VN")
        self.apis.wb_country = "VNM"
        self.assertEqual(s.state, "QUARANTINED")
        self.assertEqual(self.q("SELECT count(*) FROM obs.indicator_observations"), before)
        self.assertEqual(self.q("""SELECT count(*) FROM ingest.dq_results WHERE run_id = %s
                                   AND check_code = 'single_country' AND outcome = 'fail'""", s.run_id), 1)

    def test_6_comtrade_mirror_with_key(self):
        self.approve("UNCOMTRADE_PARTNER_MIRROR")
        os.environ["COMTRADE_API_KEY"] = "test-key-not-real"
        try:
            s = self.go("UNCOMTRADE_PARTNER_MIRROR")
        finally:
            del os.environ["COMTRADE_API_KEY"]
        self.assertEqual(s.state, "QUARANTINED", s)  # reporter 999 has no ISO code: partner_code_known fails
        comtrade_calls = [(u, h) for u, h in self.apis.calls if "comtradeapi" in u and "robots" not in u]
        self.assertTrue(comtrade_calls)
        for url, headers in comtrade_calls:
            self.assertIn("/data/v1/get/C/A/HS", url)
            self.assertEqual(headers.get("Ocp-Apim-Subscription-Key"), "test-key-not-real")
            self.assertNotIn("test-key-not-real", url)
        self.assertEqual(self.q("""SELECT count(*) FROM ingest.raw_assets WHERE source_url LIKE %s""",
                                "%test-key-not-real%"), 0)
        self.assertGreater(self.q("SELECT count(*) FROM ingest.quarantine_records WHERE run_id = %s", s.run_id), 0)

    def test_7_comtrade_mirror_loads_known_reporters(self):
        orig = FakeApis.__call__

        def only_known(apis, url, headers, timeout):
            r = orig(apis, url, headers, timeout)
            if "comtradeapi" in url:
                body = json.loads(r.body)
                body["data"] = [d for d in body["data"] if d["reporterISO"]]
                return Response(url, 200, json.dumps(body).encode(), {})
            return r

        self.apis.__class__ = type("KnownOnly", (FakeApis,), {"__call__": only_known})
        try:
            s = self.go("UNCOMTRADE_PARTNER_MIRROR")
        finally:
            self.apis.__class__ = FakeApis
        self.assertEqual(s.state, "SUCCEEDED", s)
        cfg = self.q("""SELECT config FROM catalog.connector_configs c JOIN catalog.source_datasets d USING (dataset_id)
                        WHERE d.dataset_code = 'UNCOMTRADE_PARTNER_MIRROR'""")
        from datetime import date
        years = date.today().year - 2022
        # Both flows, the same codes: what the partners bought from Viet Nam (M) and sold to it (X).
        self.assertEqual(cfg["flowCode"], ["M", "X"])
        from mi.connectors.comtrade import M49_TO_ISO3
        self.assertEqual({M49_TO_ISO3[int(r)] for r in cfg["reporters"]} & {"HKG", "CAN", "USA"}, {"HKG", "CAN", "USA"})
        self.assertEqual(len(set(cfg["reporters"])), 19)
        self.assertEqual(s.rows_new + s.rows_revised + s.rows_unchanged, 2 * 2 * len(cfg["cmdCode"]) * years)
        self.assertEqual(self.q("""SELECT count(*) FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id)
                                   WHERE d.dataset_code = 'UNCOMTRADE_PARTNER_MIRROR' AND t.is_latest
                                     AND t.flow_code = 'X'"""), 2 * len(cfg["cmdCode"]) * years)
        self.assertEqual(self.without_evidence("UNCOMTRADE_PARTNER_MIRROR"), 0)
        # Preview fallback: without a key the public preview is used.
        self.assertTrue(any("/public/v1/preview/C/A/HS" in u for u, _ in self.apis.calls))
        data_calls = [u for u, _ in self.apis.calls if "comtradeapi" in u and "/HS?" in u]
        self.assertTrue(data_calls)
        self.assertTrue(all("includeDesc=true" in u for u in data_calls), data_calls)

    def test_8_comtrade_maps_numeric_codes(self):
        """No ISO fields at all: reporters 842 and 276 are mapped from their numeric codes."""
        self.apis.comtrade_iso_off = True
        os.environ["COMTRADE_API_KEY"] = "test-key-not-real"      # the preview would stop at 500 rows
        try:
            s = self.go("UNCOMTRADE_PARTNER_MIRROR")
        finally:
            del os.environ["COMTRADE_API_KEY"]
            self.apis.comtrade_iso_off = False
        self.assertEqual(s.state, "QUARANTINED", s)  # 999 still has no code: partner_code_known fails
        reasons = [r for (r,) in self.admin.execute(
            "SELECT reason_code FROM ingest.quarantine_records WHERE run_id = %s", (s.run_id,)).fetchall()]
        self.admin.commit()
        from datetime import date
        cfg = self.q("""SELECT config FROM catalog.connector_configs c JOIN catalog.source_datasets d USING (dataset_id)
                        WHERE d.dataset_code = 'UNCOMTRADE_PARTNER_MIRROR'""")
        # Only reporter 999's rows are skipped; USA and Germany were mapped.
        self.assertEqual(s.rows_skipped, 2 * len(cfg["cmdCode"]) * (date.today().year - 2022))   # both flows
        self.assertEqual(set(reasons), {"missing_iso"})

    def test_9_nothing_loaded_is_quarantined(self):
        """Every row skipped and no rule to catch it: the run must not read as a partial success."""
        self.approve("UNCOMTRADE_VN_REPORTED")
        before = self.q("SELECT count(*) FROM obs.trade_flows")
        self.apis.comtrade_only_unknown = True
        try:
            s = self.go("UNCOMTRADE_VN_REPORTED")
        finally:
            self.apis.comtrade_only_unknown = False
        self.assertEqual(s.state, "QUARANTINED", s)
        self.assertIn("NOTHING_LOADED", s.error)
        self.assertEqual(self.q("SELECT count(*) FROM obs.trade_flows"), before)
        self.assertEqual(self.q("SELECT error_code FROM ingest.ingestion_runs WHERE run_id = %s", s.run_id),
                         "NOTHING_LOADED")
        cfg = self.q("""SELECT config FROM catalog.connector_configs c JOIN catalog.source_datasets d USING (dataset_id)
                        WHERE d.dataset_code = 'UNCOMTRADE_VN_REPORTED'""")
        self.assertEqual(len(cfg["partnerCode"].split(",")), 26)
        self.assertEqual(cfg["flowCode"], ["X", "M"])
        self.assertTrue(any("partnerCode=0,842" in u for u, _ in self.apis.calls))

    def test_9z_nso_monthly_report(self):
        self.approve("VN_NSO_SOCIOECON_MONTHLY")
        s = self.go("VN_NSO_SOCIOECON_MONTHLY")
        self.assertIn(s.state, ("SUCCEEDED", "PARTIAL_SUCCESS"), s)
        self.assertEqual((s.records_fetched, s.rows_new), (2, 20), s)   # 2 newest reports x 10 figures
        nov = """SELECT t.trade_value_usd FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id)
                 WHERE d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY' AND t.is_latest AND t.flow_code = 'X'
                   AND t.period_start = '2026-11-01' AND t.dimensions = '{}'::jsonb"""
        self.assertEqual(str(self.q(nov)), "65320000000.00")
        self.assertEqual(self.q("""SELECT count(*) FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id)
                                   WHERE d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY' AND t.is_latest
                                     AND NOT t.is_preliminary"""), 0)
        self.assertEqual(self.q("""SELECT count(*) FROM evidence.evidence_items e JOIN catalog.source_datasets d
                                   USING (dataset_id) WHERE d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY'
                                     AND e.kind = 'trade_flow' AND e.quote_excerpt LIKE %s""", "%tỷ USD%"), 20)
        self.assertEqual(self.q("""SELECT count(*) FROM obs.dataset_releases r JOIN catalog.source_datasets d
                                   USING (dataset_id) WHERE d.dataset_code = 'VN_NSO_SOCIOECON_MONTHLY'
                                     AND r.release_date = '2026-12-03' AND r.reference_period = '2026-11'"""), 1)
        # Same pages again: nothing new. A changed November figure: one revision, one new quote.
        s = self.go("VN_NSO_SOCIOECON_MONTHLY")
        self.assertEqual((s.rows_new, s.rows_revised, s.rows_unchanged), (0, 0, 20), s)
        self.apis.nso_nov_export = "65,40"
        s = self.go("VN_NSO_SOCIOECON_MONTHLY")
        self.apis.nso_nov_export = "65,32"
        self.assertEqual((s.rows_new, s.rows_revised), (0, 1), s)
        self.assertEqual(str(self.q(nov)), "65400000000.00")

    def customs(self, code, tables, urls=None):
        """Run a Customs dataset on made-up tables written as files (the PDF reading is replaced)."""
        import mi.connectors.customs as customs
        files = []
        for i, pages in enumerate(tables):
            f = Path(self.tmp.name) / f"{code}_{len(os.listdir(self.tmp.name))}_{i}.pdf"
            f.write_text(json.dumps(pages), encoding="utf-8")
            files.append(str(f))
        real = customs.pdf_words
        customs.pdf_words = lambda payload: json.loads(payload.decode("utf-8"))
        try:
            return self.run_dataset(self.conn, code, self.store, transport=self.apis, sleep=lambda s: None,
                                    config_override={"files": files, "source_urls": urls or []})
        finally:
            customs.pdf_words = real

    def test_9zz_customs_tables(self):
        self.approve("VN_CUSTOMS_TRADE_MONTHLY")
        self.approve("VN_CUSTOMS_TRADE_HALFMONTH")
        url = "https://files.customs.gov.vn/CustomsCMS/TONG_CUC/2026/5/18/2025-T12T-5X(VN-CT).pdf"
        latest = """SELECT {} FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id)
                    JOIN ref.classification_codes c USING (class_id) JOIN ref.geographies g ON g.geo_id = t.partner_geo_id
                    WHERE d.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY' AND t.is_latest AND g.code = 'USA'
                      AND c.code = 'COFFEE' AND t.frequency = 'Y' AND t.period_start = '2024-01-01'"""
        # 2024: the export loader test already put made-up 2023 and 2025 values in this dataset.
        # The half-month table goes to the half-month set only.
        s = self.customs("VN_CUSTOMS_TRADE_MONTHLY", [t020("Sơ bộ", 2024), t013()], [url, url])
        self.assertEqual((s.state, s.records_fetched, s.rows_new), ("PARTIAL_SUCCESS", 1, 13), s)
        self.assertTrue(all(c["outcome"] == "pass" for c in s.checks), s.checks)
        self.assertEqual(self.q(latest.format("t.is_preliminary")), True)
        self.assertEqual(self.q("""SELECT count(*) FROM obs.dataset_releases r JOIN catalog.source_datasets d
                                   USING (dataset_id) WHERE d.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY'
                                     AND r.release_date = '2026-05-18' AND r.reference_period = '2024-12'"""), 1)
        # The official table with the same numbers replaces every preliminary value.
        s = self.customs("VN_CUSTOMS_TRADE_MONTHLY", [t020(year=2024)])
        self.assertEqual((s.rows_new, s.rows_revised, s.rows_unchanged), (0, 13, 0), s)
        self.assertEqual(self.q(latest.format("t.is_preliminary")), False)
        self.assertEqual(str(self.q(latest.format("t.net_weight_kg"))), "95347000.000")
        # A preliminary table read again later never replaces official figures.
        s = self.customs("VN_CUSTOMS_TRADE_MONTHLY", [t020("Sơ bộ", 2024)])
        self.assertEqual((s.rows_new, s.rows_revised, s.rows_unchanged), (0, 0, 13), s)
        self.assertEqual(self.q("""SELECT count(*) FROM evidence.evidence_items e JOIN catalog.source_datasets d
                                   USING (dataset_id) WHERE d.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY'
                                     AND e.quote_excerpt LIKE %s""", "%HOA KỲ | Cà phê%"), 4)
        # Half month: groups and total; a group Customs adds later stops the run until it is mapped.
        s = self.customs("VN_CUSTOMS_TRADE_HALFMONTH", [t020(), t013()])
        self.assertEqual((s.state, s.records_fetched, s.rows_new), ("SUCCEEDED", 1, 12), s)
        self.assertEqual({c["check_code"]: c["outcome"] for c in s.checks}.get("groups_le_total"), "pass")
        s = self.customs("VN_CUSTOMS_TRADE_HALFMONTH",
                         [t013(T013_2026 + [("4 Hàng mới lạ", "USD", {"m_val": "1", "ytd_val": "2"})])])
        self.assertEqual(s.state, "QUARANTINED", s)
        self.assertIn("unmapped_group", s.error)
        # Groups that add up to more than the total are flagged, and the load stays.
        too_big = [r if r[0] != "3 Hàng hóa khác" else (r[0], r[1], {"m_val": "29.399.996.626",
                                                                         "ytd_val": "91.555.653.579"})
                   for r in T013_2026]
        s = self.customs("VN_CUSTOMS_TRADE_HALFMONTH", [t013(too_big)])
        self.assertEqual(s.state, "SUCCEEDED", s)
        self.assertEqual({c["check_code"]: c["outcome"] for c in s.checks}["groups_le_total"], "warn")

    def test_9zzz_customs_imports(self):
        self.approve("VN_CUSTOMS_TRADE_MONTHLY")
        ds = "VN_CUSTOMS_TRADE_MONTHLY"
        s = self.customs(ds, [t016(), t021()])
        self.assertEqual((s.state, s.records_fetched, s.rows_new, s.rows_skipped), ("SUCCEEDED", 2, 124, 0), s)
        self.assertTrue(all(c["outcome"] == "pass" for c in s.checks), s.checks)
        got = """SELECT {} FROM obs.trade_flows t JOIN catalog.source_datasets d USING (dataset_id)
                 JOIN ref.classification_codes c USING (class_id) JOIN ref.geographies g ON g.geo_id = t.partner_geo_id
                 WHERE d.dataset_code = 'VN_CUSTOMS_TRADE_MONTHLY' AND t.is_latest AND t.flow_code = 'M'
                   AND c.code = 'CARS' AND g.code = 'THA' AND t.dimensions = '{{}}' AND t.period_start = '2025-02-01'"""
        self.assertEqual(self.q(got.format("t.qty::int || t.qty_unit_code")), "7731COUNT")
        # Exports of the same month and partner are a separate block: large exports never hide or cause a warning.
        exports = [("THÁI LAN", None, {"m_val": "50.000.000"}), ("Hàng hóa khác", "USD", {"m_val": "50.000.000"})]
        s = self.customs(ds, [[customs_page("020.T", "Sơ bộ", ["Tháng 2 năm 2025"], exports, "10/03/2025")]])
        self.assertEqual({c["check_code"]: c["outcome"] for c in s.checks}["groups_le_total"], "pass", s.checks)
        # The same tables again change nothing; the official one replaces the preliminary one.
        s = self.customs(ds, [t016(), t021()])
        self.assertEqual((s.rows_new, s.rows_revised, s.rows_unchanged), (0, 0, 124), s)
        s = self.customs(ds, [t021("Chính thức")])
        self.assertEqual((s.rows_new, s.rows_revised), (0, 12), s)


class StoreTest(unittest.TestCase):
    def test_minio_down_is_one_clear_line(self):
        from mi.ingest.storage import StoreUnavailable, store_from_env
        try:
            import minio  # noqa: F401
        except ImportError:
            self.skipTest("minio package not installed")
        env = {"MI_MINIO_ENDPOINT": "localhost:1", "MINIO_ROOT_USER": "u", "MINIO_ROOT_PASSWORD": "p"}
        with self.assertRaisesRegex(StoreUnavailable, "MinIO"):
            store_from_env(env)


class ComtradeRequestTest(unittest.TestCase):
    def test_both_flows_use_the_same_request(self):
        from mi.connectors.comtrade import PreviewConnector

        class Ctx:
            config = {"reporterCode": "704", "partnerCode": "0,842", "flowCode": ["X", "M"], "cmdCode": ["TOTAL", "27", "8542"],
                      "start_year": 2024}

        class Http:
            urls = []

            def get(self, url, headers):
                self.urls.append(url)
                return Response(url, 200, b'{"data": []}', {})
        records = list(PreviewConnector().fetch(Ctx, Http()))
        half = len(records) // 2
        self.assertEqual([r.meta["flow"] for r in records], ["X"] * half + ["M"] * half)
        self.assertEqual([u.replace("flowCode=X", "flowCode=M") for u in Http.urls[:half]], Http.urls[half:])
        self.assertIn("cmdCode=TOTAL,27,8542", Http.urls[0])


class CustomsDownloadTest(unittest.TestCase):
    """scripts/fetch_customs_tables.py with a made-up website."""
    TODAY = date(2026, 12, 23)

    def setUp(self):
        import importlib.util
        path = Path(__file__).resolve().parents[1] / "scripts" / "fetch_customs_tables.py"
        spec = importlib.util.spec_from_file_location("fetch_customs_tables", path)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.listed, self.m.LISTED = self.m.LISTED, {}      # the search is tested without the known addresses
        self.folder = Path(tempfile.mkdtemp())
        self.calls = []

    def fetcher(self, answer, quota=None):
        def transport(url, headers, timeout):
            self.calls.append(url)
            return answer(url)
        policy = AccessPolicy(allow_domains=("files.customs.gov.vn",), respect_robots=False, min_interval_s=0,
                              user_agent="test", daily_quota=quota, max_bytes=10**6)
        return PoliteFetcher(policy, transport=transport, sleep=lambda s: None)

    def run_it(self, http, flows="MX", today=TODAY):
        self.log = []
        return self.m.download(self.folder, self.m.State(self.folder), http, self.m.wanted(today, flows), today,
                               self.log.append)

    @staticmethod
    def site(url):          # groups online on the 9th, countries on the 13th (or the next working day)
        day = date(*(int(x) for x in url.split("/")[-4:-1]))
        start = 9 if "-2" in url.rsplit("/", 1)[-1][6:] else 13
        while date(day.year, day.month, start).weekday() > 4:
            start += 1
        if "VN-CT" in url or ("(VN-SB)" in url and day.day == start):
            return Response(url, 200, b"%PDF-1.7", {})
        raise FetchFailed(url, 404, "")

    def test_finds_both_sides_and_resumes(self):
        for _ in range(20):
            before = len(self.calls)
            r = self.run_it(self.fetcher(self.site, quota=100))
            self.assertLessEqual(len(self.calls) - before, 100)
            if r == "done":
                break
            self.assertEqual(r, "limit")
        self.assertEqual((r, len(list(self.folder.glob("*.pdf")))), ("done", 144))     # 2 sides x (35 months x 2 + 2)
        self.assertEqual(len(self.calls), len(set(self.calls)))                         # nothing asked for twice
        # Once the import table is found, the export table is taken from the same address, in one request.
        self.assertEqual(len([u for u in self.calls if "X(" in u.upper().rsplit("/", 1)[-1]]), 72)
        # ... and at once, before the search for other import tables goes on.
        self.assertEqual(self.m.other_side(self.calls[0]), self.calls[1])
        n = len(self.calls)
        self.assertEqual((self.run_it(self.fetcher(self.site)), len(self.calls)), ("done", n))

    def test_other_side(self):
        url = "https://files.customs.gov.vn/CustomsCMS/TONG_CUC/2026/1/7/2025-{}(vn-sb).pdf"
        self.assertEqual(self.m.other_side(url.format("t12-2n")), url.format("t12-2x"))
        self.assertEqual(self.m.other_side(url.format("T12-5X")), url.format("T12-5N"))

    def test_dead_addresses_are_not_tried_for_the_other_side(self):
        """August 2024: online late, on the 19th. April 2024: the table by country has an odd spelling."""
        late = {"2024/9/19/2024-t8-2", "2024/9/19/2024-t8-5"}

        def site(url):
            name = url.rsplit("/", 1)[-1]
            if any(k in url for k in late) or url.endswith(
                    ("2024/5/10/2024-t4-2n(vn-sb).pdf", "2024/5/10/2024-t4-2x(vn-sb).pdf", "2024/5/10/2024-T4-5X(vn-sb).pdf")):
                return Response(url, 200, b"%PDF-1.7", {})
            raise FetchFailed(url, 404, name)
        tables = [(f, ym, False) for f in ("016.T", "021.T", "015.T", "020.T") for ym in ((2024, 8), (2024, 4), (2024, 1))]
        state, log = self.m.State(self.folder), []
        self.assertEqual(self.m.download(self.folder, state, self.fetcher(site), tables, self.TODAY, log.append), "done")
        got = {p.name for p in self.folder.glob("*.pdf")}
        self.assertEqual({n for n in got if "2024-08" in n}, {f"{f}_2024-08.pdf" for f in ("016T", "021T", "015T", "020T")})
        self.assertEqual({n for n in got if "2024-04" in n}, {"016T_2024-04.pdf", "015T_2024-04.pdf", "020T_2024-04.pdf"})
        january = [u for u in self.calls if "/2024-T1-" in u.upper()]
        self.assertTrue(january and not any("X(" in u.upper() for u in january))      # exports: nothing left to try
        self.assertEqual(len(self.calls), len(set(self.calls)))

    def test_listed_addresses(self):
        """Tables with odd addresses are found in one request; a file Customs replaced is downloaded again."""
        self.m.LISTED = self.listed
        base = self.m.BASE + "/"
        state, log = self.m.State(self.folder), []
        kept = {"020T_2024-01.pdf": "2024/2/21/2024-T1-5X(VN-SB).pdf", "021T_2024-05.pdf": "2024/6/6/2024-t5-5n(vn-sb).pdf",
                "015T_2024-06.pdf": "2024/7/9/2024-T6-2X(VN-SB).pdf"}
        for name, url in kept.items():
            (self.folder / name).write_bytes(b"%PDF-old")
            state.data["urls"][name] = base + url
            state.data["loaded"].append(name)

        def site(url):
            if url.endswith("2024-t5-5n(vn-sb).pdf"):
                raise FetchFailed(url, 404, "")
            return Response(url, 200, b"%PDF-new", {})
        tables = [("020.T", (2024, 1), False), ("021.T", (2024, 5), False), ("015.T", (2024, 6), False),
                  ("020.T", (2024, 4), False), ("016.T", (2024, 8), False)]
        for _ in range(2):                      # the second time there is nothing left to ask
            self.assertEqual(self.m.download(self.folder, state, self.fetcher(site), tables, self.TODAY, log.append), "done")
        self.assertEqual(sorted(self.calls), sorted(base + self.listed[n] for n in (
            "020T_2024-01.pdf", "021T_2024-05.pdf", "020T_2024-04.pdf", "016T_2024-08.pdf")))
        self.assertFalse([u for u in self.calls if " " in u])
        self.assertEqual((self.folder / "020T_2024-01.pdf").read_bytes(), b"%PDF-new")
        self.assertEqual((self.folder / "020T_2024-01_cu.pdf").read_bytes(), b"%PDF-old")
        self.assertEqual((self.folder / "021T_2024-05.pdf").read_bytes(), b"%PDF-old")       # not there: the old one stays
        self.assertEqual(state.data["loaded"], ["021T_2024-05.pdf", "015T_2024-06.pdf"])
        self.assertIn("GIỮ BẢN CŨ", " ".join(log))
        for name, path in self.listed.items():  # each address is of the table it is listed for
            form, ym = name[:3] + "." + name[3], (int(name[5:9]), int(name[10:12]))
            self.assertRegex(path.lower(), rf"/\d*{ym[0]}-t0?{ym[1]}-{self.m.CODES[form]}\(vn-sb\)")

    def test_country_table_near_its_twin(self):
        """Same day as the table by group until 2025 (4 April, 5 September), a few days later since 2026."""
        base = self.m.BASE
        for ym, day, first in (((2025, 3), "2025/4/4", "2025/4/4"), ((2025, 8), "2025/9/5", "2025/9/5"),
                               ((2026, 2), "2026/3/4", "2026/3/10")):
            found = {self.m.file_name("016.T", ym, False): f"{base}/{day}/{ym[0]}-t{ym[1]}-2n(vn-sb).pdf"}
            urls = list(self.m.candidates("021.T", ym, False, found))
            self.assertEqual(urls[0], f"{base}/{first}/{ym[0]}-t{ym[1]}-5n(vn-sb).pdf")
            self.assertIn(f"{base}/{day}/{ym[0]}-t{ym[1]}-5n(vn-sb).pdf", urls)
            self.assertEqual(len(urls), len(set(urls)))

    def test_a_table_not_online_yet_is_asked_for_again(self):
        def nothing(url):
            raise FetchFailed(url, 404, "")
        early = date(2024, 2, 7)                # the only month is January 2024
        self.assertEqual(self.run_it(self.fetcher(nothing), "M", early), "done")
        self.assertTrue(all(self.m.day_of(u) <= early for u in self.calls))
        self.assertTrue(any("CHƯA ĐĂNG" in line for line in self.log), self.log)
        self.assertTrue(all(self.m.day_of(u) < early for u in self.m.State(self.folder).data["missing"]))

    def test_a_refusal_or_no_network_stops_and_marks_nothing(self):
        def refuse(url):
            raise FetchFailed(url, 403, "")

        def offline(url):
            raise OSError("getaddrinfo failed")
        for answer in (refuse, offline):
            self.calls.clear()
            self.assertEqual(self.run_it(self.fetcher(answer)), "stopped")
            self.assertEqual(len(self.calls), 3)
            self.assertEqual(self.m.State(self.folder).data["missing"], [])


if __name__ == "__main__":
    unittest.main()
