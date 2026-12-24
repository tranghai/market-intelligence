"""Customs statistics tables (Cục Hải quan, PDF). Draft by Claude, 2026-12-21.

The Customs website publishes its statistics as PDF tables. This connector reads these. The export
tables were checked against real files on 2026-12-21. The import tables have the same columns;
016.T and 021.T were checked against 47 real files on 2026-12-23:

  013.K  exports by half month ("Kỳ 1" = days 1 to 15, "Kỳ 2" = the rest), by main commodity
         group, always preliminary ("Sơ bộ")
  015.T  exports by month, by main commodity group, preliminary
  020.T  exports by country and main commodity group, by month, preliminary ("Sơ bộ") or
         official ("Chính thức"); the official table for December is the year's final word
  014.K, 016.T, 021.T  the same three tables for imports. By country, 021.T has no national total.

What it writes (obs.trade_flows, reporter Viet Nam, flow X for exports, M for imports):
  * the period's value: frequency M (H for 013.K), dimensions {};
  * year to date, period from 1 January: frequency M with {"ytd_months": n} like the NSO connector;
    013.K: frequency H with {"ytd_to": "YYYY-MM-DD"}; a 12-month total is written as frequency Y
    with dimensions {} instead, so a year's figure is found the same way as in the baseline;
  * "TỔNG TRỊ GIÁ" as commodity HS2022 TOTAL; "Trong đó: Doanh nghiệp có vốn đầu tư trực tiếp
    nước ngoài" as TOTAL with {"ownership": "fdi"};
  * net weight in kg for groups the table gives in tonnes, a count for whole cars ("Chiếc");
  * not the percent columns of 015.T (they follow from the values).
Each value carries the printed row as its quote, so a brief can cite the table and page.

Files come from two places: config "files" (local paths, for tables saved from the website by
hand, which is how they were got so far) with optional "source_urls" in the same order, and
config "urls" (fetched through the polite fetcher). Only the forms in config "forms" are read,
so the monthly and the half-month dataset can be given the same files.

The page layout is read from word positions (pdfplumber), not from text order: a cell left
empty in the PDF would otherwise shift every number after it into the wrong column.
"""
from __future__ import annotations

import calendar
import io
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any, Iterator

from mi.connectors.contract import FetchContext, ParsedBatch, RawRecord, Release, TradePoint

VNM = ("ISO3166", "VNM")
WORLD = ("MI_AGG", "WLD")
TOTAL = ("HS2022", "TOTAL")
GOODS = "VN_CUSTOMS_GOODS"
FLOWS = {"013.K": "X", "015.T": "X", "020.T": "X", "014.K": "M", "016.T": "M", "021.T": "M"}
SUPPORTED_FORMS = tuple(FLOWS)
HALF_MONTH_FORMS = ("013.K", "014.K")
COUNTRY_FORMS = ("020.T", "021.T")

NUM = re.compile(r"^-?\d{1,3}(?:\.\d{3})*$")
PCT = re.compile(r"^-?\d+,\d+$")

# Group name as printed -> VN_CUSTOMS_GOODS code. Keep in step with migrations 0009 and 0017 (a test checks).
# The March 2026 list split "Kim loại thường khác và sản phẩm" into two groups and added six;
# the old and new names keep separate codes so a series never silently changes meaning.
GROUPS: dict[str, str] = {
    "Hàng thủy sản": "SEAFOOD",
    "Hàng rau quả": "FRUIT_VEG",
    "Hạt điều": "CASHEW",
    "Cà phê": "COFFEE",
    "Chè": "TEA",
    "Hạt tiêu": "PEPPER",
    "Quế và hoa quế": "CINNAMON",
    "Gạo": "RICE",
    "Sắn và các sản phẩm từ sắn": "CASSAVA_PRODUCTS",
    "Sắn": "CASSAVA",
    "Dầu mỡ động thực vật": "ANIMAL_VEG_OILS",
    "Bánh kẹo và các sản phẩm từ ngũ cốc": "CONFECTIONERY_CEREALS",
    "Thức ăn gia súc và nguyên liệu": "ANIMAL_FEED",
    "Chế phẩm thực phẩm khác": "OTHER_FOOD_PREPARATIONS",
    "Quặng và khoáng sản khác": "ORES_MINERALS",
    "Clanhke và xi măng": "CLINKER_CEMENT",
    "Than các loại": "COAL",
    "Dầu thô": "CRUDE_OIL",
    "Xăng dầu các loại": "PETROLEUM_PRODUCTS",
    "Hóa chất": "CHEMICALS",
    "Sản phẩm hóa chất": "CHEMICAL_PRODUCTS",
    "Phân bón các loại": "FERTILIZERS",
    "Chất dẻo nguyên liệu": "PLASTICS_PRIMARY",
    "Sản phẩm từ chất dẻo": "PLASTIC_PRODUCTS",
    "Cao su": "RUBBER",
    "Sản phẩm từ cao su": "RUBBER_PRODUCTS",
    "Túi xách, ví, vali, mũ, ô, dù": "BAGS_HATS_UMBRELLAS",
    "Sản phẩm mây, tre, cói và thảm": "RATTAN_BAMBOO_CARPETS",
    "Gỗ và sản phẩm gỗ": "WOOD",
    "Sản phẩm gỗ": "WOOD_PRODUCTS",
    "Giấy và các sản phẩm từ giấy": "PAPER",
    "Xơ, sợi dệt các loại": "YARN_FIBRES",
    "Hàng dệt, may": "TEXTILES",
    "Vải các loại": "FABRICS",
    "Vải mành, vải kỹ thuật khác": "TECHNICAL_FABRICS",
    "Giày dép các loại": "FOOTWEAR",
    "Nguyên phụ liệu dệt, may, da, giày": "TEXTILE_LEATHER_INPUTS",
    "Sản phẩm dệt đã hoàn thiện khác": "OTHER_MADE_UP_TEXTILES",
    "Sản phẩm gốm, sứ": "CERAMICS",
    "Thủy tinh và các sản phẩm từ thủy tinh": "GLASS",
    "Đá quý, kim loại quý và sản phẩm": "PRECIOUS_STONES_METALS",
    "Sắt thép các loại": "IRON_STEEL",
    "Sản phẩm từ sắt thép": "IRON_STEEL_PRODUCTS",
    "Kim loại thường khác và sản phẩm": "BASE_METALS_AND_PRODUCTS",
    "Kim loại thường khác": "BASE_METALS",
    "Đồng": "COPPER",
    "Sản phẩm từ kim loại thường khác": "BASE_METAL_PRODUCTS",
    "Máy vi tính, sản phẩm điện tử và linh kiện": "ELECTRONICS",
    "Hàng điện gia dụng và linh kiện": "HOUSEHOLD_ELECTRICAL",
    "Điện thoại các loại và linh kiện": "PHONES",
    "Máy ảnh, máy quay phim và linh kiện": "CAMERAS",
    "Máy móc, thiết bị, dụng cụ phụ tùng khác": "MACHINERY",
    "Dây điện và dây cáp điện": "WIRES_CABLES",
    "Phương tiện vận tải và phụ tùng": "TRANSPORT_EQUIPMENT",
    "Tàu thuyền các loại": "SHIPS",
    "Phụ tùng ô tô": "AUTO_PARTS",
    "Sản phẩm nội thất từ chất liệu khác gỗ": "NON_WOOD_FURNITURE",
    "Đồ chơi, dụng cụ thể thao và bộ phận": "TOYS_SPORTS",
    "Hàng hóa khác": "OTHER_GOODS",
    # Import tables only. Where the import name covers something else than the export one ("Giấy các
    # loại" against "Giấy và các sản phẩm từ giấy"), it has its own code.
    "Thịt và các sản phẩm từ thịt": "MEAT",
    "Thịt lợn và các sản phẩm từ thịt lợn": "PORK",
    "Sữa và sản phẩm sữa": "DAIRY",
    "Lúa mì": "WHEAT",
    "Ngô": "MAIZE",
    "Đậu tương": "SOYBEANS",
    "Nguyên phụ liệu thuốc lá": "TOBACCO_INPUTS",
    "Khí đốt hóa lỏng": "LPG",
    "Sản phẩm khác từ dầu mỏ": "OTHER_PETROLEUM",
    "Nguyên phụ liệu dược phẩm": "PHARMA_INPUTS",
    "Dược phẩm": "PHARMACEUTICALS",
    "Chất thơm, mỹ phẩm và chế phẩm vệ sinh": "COSMETICS_TOILETRIES",
    "Thuốc trừ sâu và nguyên liệu": "PESTICIDES",
    "Giấy các loại": "PAPER_PRIMARY",
    "Sản phẩm từ giấy": "PAPER_PRODUCTS",
    "Bông các loại": "COTTON",
    "Phế liệu sắt thép": "SCRAP_IRON_STEEL",
    "Máy móc, thiết bị, dụng cụ, phụ tùng khác": "MACHINERY",
    "Ô tô nguyên chiếc các loại": "CARS",
    "Ô tô 9 chỗ ngồi trở xuống": "CARS_UP_TO_9_SEATS",
    "Ô tô trên 9 chỗ ngồi": "CARS_OVER_9_SEATS",
    "Ô tô vận tải": "TRUCKS",
    "Linh kiện, phụ tùng ô tô": "CAR_COMPONENTS",
    "Xe máy và linh kiện, phụ tùng": "MOTORCYCLES",
    "Phương tiện vận tải khác và phụ tùng": "OTHER_TRANSPORT_EQUIPMENT",
}

# Country or territory name as printed in 020.T and 021.T -> ISO 3166 alpha-3. Keep in step with
# migrations 0009 and 0017.
COUNTRIES: dict[str, str] = {
    "ACMENIA": "ARM", "ÁCHENTINA": "ARG", "AI CẬP": "EGY", "AILEN": "IRL", "AIXƠLEN": "ISL", "ẤN ĐỘ": "IND",
    "ANGIÊRI": "DZA", "ĂNGGÔLA": "AGO", "ANH": "GBR", "ÁO": "AUT", "ARẬP XÊÚT": "SAU", "BA LAN": "POL",
    "BĂNGLAĐÉT": "BGD", "BÊLARUT": "BLR", "BỈ": "BEL", "BỜ BIỂN NGÀ": "CIV", "BỒ ĐÀO NHA": "PRT",
    "BRAXIN": "BRA", "BRUNÂY": "BRN", "BUNGARI": "BGR", "TIỂU VƯƠNG QUỐC ARẬP THỐNG NHẤT": "ARE",
    "CADẮCXTAN": "KAZ", "CAMPUCHIA": "KHM", "CANAĐA": "CAN", "CHI LÊ": "CHL", "CÔOÉT": "KWT",
    "CÔLÔMBIA": "COL", "CRÔATIA": "HRV", "ĐÀI LOAN": "TWN", "ĐAN MẠCH": "DNK", "ĐÔNG TIMO": "TLS",
    "ĐỨC": "DEU", "EXTÔNIA": "EST", "GANA": "GHA", "HÀ LAN": "NLD", "HÀN QUỐC": "KOR", "HOA KỲ": "USA",
    "HỒNG KÔNG": "HKG", "HUNGARI": "HUN", "HY LẠP": "GRC", "INĐÔNÊXIA": "IDN", "IRẮC": "IRQ",
    "ITALIA": "ITA", "ISRAEN": "ISR", "KÊNIA": "KEN", "KIECGIKISTAN": "KGZ", "LÀO": "LAO",
    "LATVIA": "LVA", "LÍTVA": "LTU", "LÚCXĂMBUA": "LUX", "MALAIXIA": "MYS", "MANTA": "MLT",
    "MÊ HI CÔ": "MEX", "MIANMA": "MMR", "MÔDĂMBÍC": "MOZ", "NAUY": "NOR", "NAM PHI": "ZAF",
    "NIUZILÂN": "NZL", "NGA": "RUS", "NHẬT BẢN": "JPN", "NIGIÊRIA": "NGA", "ÔXTRÂYLIA": "AUS",
    "PAKIXTAN": "PAK", "PANAMA": "PAN", "PÊRU": "PER", "PHẦN LAN": "FIN", "PHÁP": "FRA",
    "PHILIPPIN": "PHL", "RUMANI": "ROU", "SÉC": "CZE", "SINGAPO": "SGP", "SÍP": "CYP",
    "XLÔVAKIA": "SVK", "XLÔVENHIA": "SVN", "SRILANCA": "LKA", "TANZANIA": "TZA", "TÂY BAN NHA": "ESP",
    "THÁI LAN": "THA", "THỔ NHĨ KỲ": "TUR", "THỤY ĐIỂN": "SWE", "THỤY SỸ": "CHE", "TÔGÔ": "TGO",
    "TRUNG QUỐC": "CHN", "UCRAINA": "UKR", "XÊNÊGAN": "SEN",
    "CAMƠRUN": "CMR", "CỘNG HÒA CÔNG GÔ": "COG", "QUATA": "QAT", "TUYNIDI": "TUN",
}


def _norm(s: str) -> str:
    s = unicodedata.normalize("NFC", s).strip()
    s = re.sub(r"^[-–]\s*", "", s).rstrip(":").strip()
    s = re.sub(r"\s*,\s*", ", ", s)
    return re.sub(r"\s+", " ", s)


_GROUP_KEYS = {_norm(k).casefold(): v for k, v in GROUPS.items()}
_COUNTRY_KEYS = {_norm(k).upper(): v for k, v in COUNTRIES.items()}


def group_code(label: str) -> str | None:
    return _GROUP_KEYS.get(_norm(label).casefold())


def country_code(label: str) -> str | None:
    return _COUNTRY_KEYS.get(_norm(label).upper())


def vn_int(s: str) -> Decimal:
    return Decimal(s.replace(".", ""))


def _dmy(s: str) -> date:
    d, m, y = (int(x) for x in s.split("/"))
    return date(y, m, d)


# --- reading the PDF --------------------------------------------------------------------------

Word = dict[str, Any]          # {"text", "x0", "x1", "top"}


def pdf_words(payload: bytes) -> list[list[Word]]:
    """One list of words per page, with their positions."""
    import pdfplumber   # imported here so the rest of the package works without it

    pages: list[list[Word]] = []
    with pdfplumber.open(io.BytesIO(payload)) as pdf:
        for page in pdf.pages:
            pages.append([{"text": w["text"], "x0": float(w["x0"]), "x1": float(w["x1"]),
                           "top": float(w["top"])} for w in page.extract_words(x_tolerance=1.5, y_tolerance=2)])
    return pages


def page_lines(words: list[Word]) -> list[list[Word]]:
    """Words grouped into printed lines, left to right."""
    lines: list[tuple[float, list[Word]]] = []
    for w in sorted(words, key=lambda w: (w["top"], w["x0"])):
        if lines and abs(lines[-1][0] - w["top"]) <= 2.5:
            lines[-1][1].append(w)
        else:
            lines.append((w["top"], [w]))
    return [sorted(ws, key=lambda w: w["x0"]) for _, ws in lines]


def _text(line: list[Word]) -> str:
    return " ".join(w["text"] for w in line)


@dataclass
class Row:
    page: int
    kind: str                       # total | fdi | group | sub | country
    label: str
    unit: str | None
    cells: dict[str, str]
    country: str | None = None      # 020.T, 021.T: the country block the row is in


@dataclass
class Table:
    form: str | None = None
    preliminary: bool = True
    year: int | None = None
    month: int | None = None
    half: int | None = None
    period_from: date | None = None
    period_to: date | None = None
    printed_on: date | None = None
    rows: list[Row] = field(default_factory=list)
    skipped: list[dict[str, Any]] = field(default_factory=list)


MEASURES = {
    4: ["m_qty", "m_val", "ytd_qty", "ytd_val"],
    8: ["m_qty", "m_val", "mom_qty", "mom_val", "ytd_qty", "ytd_val", "yoy_qty", "yoy_val"],
}


def _anchors(line: list[Word]) -> list[float]:
    """Right edges of the column headings: each 'Lượng', and each 'Trị giá' (ending in '(USD)' or 'giá')."""
    out: list[tuple[str, float]] = []
    for w in line:
        if w["text"] == "Lượng":
            out.append(("q", w["x1"]))
        elif w["text"] == "giá":
            out.append(("v", w["x1"]))
        elif w["text"] == "(USD)" and out and out[-1][0] == "v":
            out[-1] = ("v", w["x1"])
    return [x for _, x in out]


def read_header(table: Table, pages: list[list[Word]]) -> None:
    head = " \n".join(_text(ln) for ln in page_lines(pages[0])[:14]) if pages else ""
    m = re.search(r"Biểu số\s*(\d{3}\.[A-Z])", head)
    table.form = m.group(1) if m else None
    table.preliminary = "Chính thức" not in head
    if (m := re.search(r"Kỳ\s+([12])\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})", head)):
        table.half, table.month, table.year = int(m.group(1)), int(m.group(2)), int(m.group(3))
    elif (m := re.search(r"Tháng\s+(\d{1,2})\s+năm\s+(\d{4})", head)):
        table.month, table.year = int(m.group(1)), int(m.group(2))
    if (m := re.search(r"Từ ngày\s+(\d{2}/\d{2}/\d{4})\s+đến hết ngày\s+(\d{2}/\d{2}/\d{4})", head)):
        table.period_from, table.period_to = _dmy(m.group(1)), _dmy(m.group(2))
    for words in reversed(pages):
        if (m := re.search(r"Ngày in:\s*(\d{2}/\d{2}/\d{4})", _text(page_lines(words)[-1] if words else []) + " "
                           + " ".join(_text(ln) for ln in page_lines(words)[-4:]))):
            table.printed_on = _dmy(m.group(1))
            break


def parse_tables(pages: list[list[Word]]) -> Table:
    """Rows of a Customs table, with each number put in its column."""
    table = Table()
    read_header(table, pages)
    country: str | None = None
    prev: Row | None = None
    for pno, words in enumerate(pages):
        anchors: list[float] | None = None
        unit_x: float | None = None
        for line in page_lines(words):
            texts = [w["text"] for w in line]
            if "ĐVT" in texts:
                unit_x = next(w["x0"] for w in line if w["text"] == "ĐVT")
                continue
            if "Lượng" in texts:
                anchors = _anchors(line)
                if len(anchors) not in MEASURES:
                    table.skipped.append({"reason": "columns_not_understood", "page": pno + 1,
                                          "columns": len(anchors)})
                    anchors = None
                prev = None
                continue
            if anchors is None or unit_x is None:
                continue
            cut = unit_x - 12
            if line[0]["x0"] >= cut:            # page footer, print date
                continue
            label_ws = [w for w in line if w["x0"] < cut]
            rest = [w for w in line if w["x0"] >= cut]
            nums = [w for w in rest if NUM.match(w["text"]) or PCT.match(w["text"])]
            unit_ws = [w for w in rest if w not in nums]
            label = _text(label_ws)
            if not nums and not unit_ws:
                # A label that ran onto a second line: "TIỂU VƯƠNG QUỐC" / "ARẬP THỐNG NHẤT".
                if prev is not None and label:
                    prev.label = f"{prev.label} {label}"
                    if prev.kind == "country":
                        country = prev.label
                continue
            names = MEASURES[len(anchors)]
            cells: dict[str, str] = {}
            clash = False
            for w in nums:
                k = min(range(len(anchors)), key=lambda i: abs(anchors[i] - w["x1"]))
                if abs(anchors[k] - w["x1"]) > 30 or names[k] in cells:
                    clash = True
                cells[names[k]] = w["text"]
            if clash:
                table.skipped.append({"reason": "cell_not_aligned", "page": pno + 1, "line": _text(line)[:200]})
                prev = None
                continue
            stt = None
            if label_ws and re.fullmatch(r"\d{1,3}", label_ws[0]["text"]):
                stt, label = label_ws[0]["text"], _text(label_ws[1:])
            # A change of 1000% or more is printed without a decimal ("3214"), so it is not taken as a number
            # above and ends up here, behind the unit: "Tấn 3214 1753" (coal, 015.T of January 2025).
            unit = re.sub(r"(\s+\d+)+$", "", _text(unit_ws)) or None
            if label.upper().startswith("TỔNG TRỊ GIÁ"):
                kind = "total"
            elif label.startswith("Trong đó"):
                kind = "fdi"
            elif label.startswith(("-", "–")):
                kind = "sub"
            elif unit is None and stt is None and label and label == label.upper():
                kind = "country"
                country = label
            elif unit is not None:
                kind = "group"
            else:
                table.skipped.append({"reason": "row_not_understood", "page": pno + 1, "line": _text(line)[:200]})
                prev = None
                continue
            row = Row(page=pno + 1, kind=kind, label=label, unit=unit, cells=cells,
                      country=label if kind == "country" else country)
            table.rows.append(row)
            prev = row
    # A country name finished on the next line: carry the full name to the rows under it.
    current = None
    for r in table.rows:
        if r.kind == "country":
            current = r.country = r.label
        elif r.country is not None:
            r.country = current
    return table


# --- turning rows into values ---------------------------------------------------------------

def _quote(form: str, row: Row) -> str:
    parts = [p for p in (row.country if row.kind != "country" else None, row.label, row.unit) if p]
    nums = [row.cells[k] for k in ("m_qty", "m_val", "ytd_qty", "ytd_val") if k in row.cells]
    return f"Biểu {form}: " + " | ".join(parts + nums)


def to_points(table: Table) -> tuple[list[TradePoint], list[dict[str, Any]]]:
    """TradePoints for every value of the table, and what could not be used."""
    skipped = list(table.skipped)
    form, y, m = table.form, table.year, table.month
    if form not in SUPPORTED_FORMS or not y or not m:
        skipped.append({"reason": "form_not_supported" if form else "form_unknown", "form": form})
        return [], skipped
    last_day = calendar.monthrange(y, m)[1]
    if form in HALF_MONTH_FORMS:
        start = table.period_from or date(y, m, 1 if table.half == 1 else 16)
        end = table.period_to or date(y, m, 15 if table.half == 1 else last_day)
        freq, ref = "H", f"{y}-{m:02d}-H{table.half}"
        ytd_dims: dict[str, Any] = {"ytd_to": end.isoformat()}
        ytd_freq = "H"
    else:
        start, end, freq, ref = date(y, m, 1), date(y, m, last_day), "M", f"{y}-{m:02d}"
        ytd_dims, ytd_freq = ({}, "Y") if m == 12 else ({"ytd_months": m}, "M")
    points: list[TradePoint] = []
    bad_countries: dict[str, int] = {}
    for row in table.rows:
        partner = WORLD
        if form in COUNTRY_FORMS:
            iso = country_code(row.country or "")
            if iso is None:
                bad_countries[row.country or ""] = bad_countries.get(row.country or "", 0) + 1
                continue
            partner = ("ISO3166", iso)
        dims: dict[str, Any] = {}
        if row.kind in ("total", "country"):
            commodity = TOTAL
        elif row.kind == "fdi":
            commodity, dims = TOTAL, {"ownership": "fdi"}
        else:
            code = group_code(row.label)
            if code is None:
                # An indented item is part of a group that is loaded, so a new one does not stop the run.
                skipped.append({"reason": "unknown_group" if row.kind == "group" else "unknown_subitem",
                                "group": row.label, "page": row.page})
                continue
            commodity = (GOODS, code)
        if row.unit not in (None, "USD", "Tấn", "Chiếc"):
            skipped.append({"reason": "unit_not_supported", "unit": row.unit, "group": row.label})
        quote = _quote(form, row)
        for val_key, qty_key, p_start, p_freq, p_dims in (
                ("m_val", "m_qty", start, freq, dims),
                ("ytd_val", "ytd_qty", date(y, 1, 1), ytd_freq, {**dims, **ytd_dims})):
            if val_key not in row.cells:
                continue
            weight = count = None
            if row.unit == "Tấn" and qty_key in row.cells:
                weight = vn_int(row.cells[qty_key]) * 1000
            elif row.unit == "Chiếc" and qty_key in row.cells:
                count = vn_int(row.cells[qty_key])
            points.append(TradePoint(
                reporter=VNM, partner=partner, flow_code=FLOWS[form], commodity=commodity,
                period_start=p_start, period_end=end if p_freq != "Y" else date(y, 12, 31), frequency=p_freq,
                value_usd=vn_int(row.cells[val_key]), net_weight_kg=weight, reference_period=ref,
                quantity=count, quantity_unit="COUNT" if count is not None else None,
                dimensions=p_dims, is_preliminary=table.preliminary,
                locator={"form": form, "page": row.page, "row": row.label, "country": row.country,
                         "column": "month" if val_key == "m_val" else "year_to_date", "quote": quote},
            ))
    for name, n in bad_countries.items():
        skipped.append({"reason": "unknown_country", "country": name, "rows": n})
    return points, skipped


def check_sums(table: Table) -> list[dict[str, Any]]:
    """Groups that do not add up to their total (sub-items excluded), per block and column."""
    blocks: dict[str | None, list[Row]] = {}
    for r in table.rows:
        blocks.setdefault(r.country if table.form in COUNTRY_FORMS else None, []).append(r)
    out = []
    for name, rows in blocks.items():
        total = next((r for r in rows if r.kind in ("total", "country")), None)
        if total is None:
            continue
        for col in ("m_val", "ytd_val"):
            if col not in total.cells:
                continue
            s = sum(vn_int(r.cells[col]) for r in rows if r.kind == "group" and col in r.cells)
            if s != vn_int(total.cells[col]):
                out.append({"block": name, "column": col, "total": str(vn_int(total.cells[col])), "sum": str(s)})
    return out


def release_date_from_url(url: str | None) -> date | None:
    """files.customs.gov.vn/CustomsCMS/TONG_CUC/2026/5/18/... -> 2026-05-18 (the day it was put online)."""
    m = re.search(r"/TONG_CUC/(\d{4})/(\d{1,2})/(\d{1,2})/", url or "")
    return date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


class CustomsPdfConnector:
    source_code = "VN_CUSTOMS"

    def discover(self, ctx: FetchContext) -> list[dict[str, Any]]:
        return ([{"file": f} for f in ctx.config.get("files") or []]
                + [{"url": u} for u in ctx.config.get("urls") or []])

    def fetch(self, ctx: FetchContext, http: Any) -> Iterator[RawRecord]:
        cfg = ctx.config
        forms = tuple(cfg.get("forms") or SUPPORTED_FORMS)
        files = list(cfg.get("files") or [])
        urls_for_files = list(cfg.get("source_urls") or [])
        items: list[tuple[str, bytes, str | None, int | None]] = []
        for i, f in enumerate(files):
            p = Path(f)
            items.append((p.name, p.read_bytes(), urls_for_files[i] if i < len(urls_for_files) else None, None))
        for u in cfg.get("urls") or []:
            resp = http.get(u)
            items.append((u.rsplit("/", 1)[-1], resp.body, u, resp.status))
        for name, payload, url, status in items:
            pages = pdf_words(payload)
            head = Table()
            read_header(head, pages)
            if head.form not in forms:
                continue                     # the other Customs dataset reads it
            label = (f"{head.year}-{head.month:02d}" + (f"-H{head.half}" if head.half else "")
                     if head.year and head.month else None)
            yield RawRecord(
                source_url=url or f"file:{name}", fetched_at=datetime.now(timezone.utc),
                content_type="application/pdf", payload=payload, file_name=name, http_status=status,
                release=Release(release_date_from_url(url) or head.printed_on, label,
                                is_preliminary=head.preliminary),
                meta={"form": head.form},
            )

    def parse(self, record: RawRecord) -> ParsedBatch:
        table = parse_tables(pdf_words(record.payload))
        points, skipped = to_points(table)
        return ParsedBatch(trades=points, skipped=skipped)

    def get_next_cursor(self, ctx: FetchContext, fetched: list[RawRecord]) -> dict[str, Any]:
        labels = sorted(r.release.period_label for r in fetched if r.release and r.release.period_label)
        cur = dict(ctx.cursor or {})
        if labels and labels[-1] > str(cur.get("latest_table", "")):
            cur["latest_table"] = labels[-1]
        return cur


# The registry named the class before the tables were seen to be PDF; keep the old name working.
CustomsWorkbookConnector = CustomsPdfConnector
