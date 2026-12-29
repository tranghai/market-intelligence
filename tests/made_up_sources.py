"""Made-up answers of the sources, in the shapes of the real ones. All numbers are invented."""
import io
import json
import urllib.parse
import zipfile
from pathlib import Path

from mi.data_pipeline.application.ports.sources import FetchFailed, Response

RULES_TEXT = """BỘ CÔNG THƯƠNG
THÔNG TƯ QUY ĐỊNH VỀ QUY TẮC XUẤT XỨ HÀNG HÓA TRONG HIỆP ĐỊNH THỬ NGHIỆM
Chương I
QUY ĐỊNH CHUNG
Điều 1. Phạm vi điều chỉnh
Thông tư này quy định về quy tắc xuất xứ hàng hóa trong Hiệp định thử nghiệm giữa hai bên.
Điều 2. Đối tượng áp dụng
1. Cơ quan, tổ chức cấp giấy chứng nhận xuất xứ.
2. Thương nhân xuất khẩu, nhập khẩu hàng hóa.
Chương II
XÁC ĐỊNH XUẤT XỨ HÀNG HÓA
Điều 3. Hàng dệt may
Hàng dệt may được coi là có xuất xứ khi vải được dệt và cắt may tại lãnh thổ của một Bên, theo quy tắc từ vải trở đi.
Điều 4. Cà phê
Cà phê nhân được coi là có xuất xứ thuần túy khi được trồng và thu hoạch tại lãnh thổ của một Bên.
"""


def make_docx(paragraphs, table=None):
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    if table:
        body += "<w:tbl>" + "".join("<w:tr>" + "".join(f"<w:tc><w:p><w:r><w:t>{c}</w:t></w:r></w:p></w:tc>" for c in row)
                                    + "</w:tr>" for row in table) + "</w:tbl>"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="{w}"><w:body>{body}</w:body></w:document>')
    return buf.getvalue()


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
<p>Tổng mức bán lẻ hàng hóa và doanh thu dịch vụ tiêu dùng theo giá hiện hành tháng {month_word} năm {year} ước đạt
600,5 nghìn tỷ đồng, tăng 2,0% so với tháng trước và tăng 12,5% so với cùng kỳ năm trước. Tính chung {n} tháng năm {year},
tổng mức bán lẻ hàng hóa và doanh thu dịch vụ tiêu dùng theo giá hiện hành ước đạt 6.100,0 nghìn tỷ đồng, tăng 10,1% so với
cùng kỳ năm trước, nếu loại trừ yếu tố giá tăng 7,0%.</p>
<p><em>Vận tải hàng hóa</em> tháng {month_word} ước đạt 250,3 triệu tấn hàng hóa vận chuyển, tăng 2,2% so với tháng trước
và 50,0 tỷ tấn.km luân chuyển. Tính chung {n} tháng năm {year}, vận tải hàng hóa ước đạt 2.500,8 triệu tấn hàng hóa vận
chuyển, tăng 9,0% so với cùng kỳ năm trước.</p>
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

    def __call__(self, url, headers, timeout):  # noqa: C901 - one branch for each address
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
    words = [_w("Biểu", 453, 20), _w("số", 479, 20), _w(f"{form}/BCB-TC", 493, 20),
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
