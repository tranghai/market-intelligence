"""NSO monthly socio-economic report: goods trade, retail sales and freight.

The National Statistics Office (nso.gov.vn) posts one report a month, as a web page.
Its trade part ("Xuất, nhập khẩu hàng hóa") is prose, not a table, so each figure is
read from its sentence, and the sentence is kept as the evidence quote.

Config (catalog.connector_configs.config):
  {"listing_url": "https://www.nso.gov.vn/tag/bao-cao-tinh-hinh-kinh-te-xa-hoi-hang-thang/",
   "refetch_periods": 2}
  Optional "urls": [...] reads those report pages instead of the listing.
The listing gives each report's title, and the title gives the month: "tháng Mười Một
và 11 tháng năm 2026", "quý III và 9 tháng năm 2026", "Quý II và sáu tháng đầu năm 2026",
"quý I năm 2026". Slugs are not regular, so they are never parsed.

Points (all obs.trade_flows, reporter VNM, commodity TOTAL, is_preliminary: the trade
figures are Customs' preliminary numbers given to NSO before the month closes):
  * exports and imports of the report month, partner World, frequency M, dimensions {};
  * year to date, partner World, period from 1 January, dimensions {"ytd_months": n};
  * year to date by ownership, dimensions {"ytd_months": n, "ownership": "domestic"|"fdi"};
  * the largest export market and the largest import market, year to date.
Balances and shares are not stored: they follow from the stored values.

Retail sales (with their growth, as NSO publishes it) and freight, of the month and of the year to date, go to
obs.indicator_observations; the period tells the two apart.
"""
from __future__ import annotations

import calendar
import html as htmllib
import re
import unicodedata
from collections.abc import Iterator
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from mi.data_pipeline.application.ports.sources import HttpClient
from mi.data_pipeline.domain.ingestion import FetchContext, ParsedBatch, RawRecord, Release
from mi.data_pipeline.domain.observations import IndicatorPoint, TradePoint

LISTING_URL = "https://www.nso.gov.vn/tag/bao-cao-tinh-hinh-kinh-te-xa-hoi-hang-thang/"
VNM = ("ISO3166", "VNM")
WORLD = ("MI_AGG", "WLD")
TOTAL = ("HS2022", "TOTAL")

MONTH_WORDS = {
    "một": 1, "giêng": 1, "hai": 2, "ba": 3, "tư": 4, "bốn": 4, "năm": 5, "sáu": 6, "bảy": 7,
    "tám": 8, "chín": 9, "mười": 10, "mười một": 11, "mười hai": 12, "chạp": 12,
}
NUMBER_WORDS = {"hai": 2, "ba": 3, "bốn": 4, "năm": 5, "sáu": 6, "bảy": 7, "tám": 8, "chín": 9,
                "mười": 10, "mười một": 11, "mười hai": 12}
QUARTER_END = {"i": 3, "ii": 6, "iii": 9, "iv": 12}
# Names NSO uses for the largest markets; others are skipped with a reason, not guessed.
COUNTRY_ISO3 = {
    "hoa kỳ": "USA", "mỹ": "USA", "trung quốc": "CHN", "hàn quốc": "KOR", "nhật bản": "JPN",
    "đài loan": "TWN", "hồng kông": "HKG", "thái lan": "THA", "ấn độ": "IND", "đức": "DEU",
    "hà lan": "NLD", "anh": "GBR", "úc": "AUS", "ô-xtrây-li-a": "AUS", "ôxtrâylia": "AUS",
}

_TAG = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
NUM = r"(\d{1,3}(?:\.\d{3})*(?:,\d+)?)"


def to_text(fragment: str) -> str:
    """HTML to one line of plain text: tags out, entities decoded, spaces collapsed. NSO writes some accents as marks of
    their own ("ả" in two characters); they are joined, or no Vietnamese word would match."""
    text = _TAG.sub(" ", fragment)
    return _SPACE.sub(" ", unicodedata.normalize("NFC", htmllib.unescape(text))).strip()


def vn_number(s: str) -> Decimal:
    """'1.137,17' -> Decimal('1137.17')."""
    return Decimal(s.replace(".", "").replace(",", "."))


def billion_usd(s: str) -> Decimal:
    return (vn_number(s) * Decimal(1_000_000_000)).quantize(Decimal("0.01"))


def period_of_title(title: str) -> tuple[int, int] | None:
    """(year, last month covered) from a report title, or None if it is not a monthly report."""
    t = title.lower().replace("–", "-")
    y = re.search(r"năm (\d{4})", t)
    if not y or "kinh tế" not in t:
        return None
    year = int(y.group(1))
    n = re.search(r"và (\d{1,2}) tháng", t)
    if n:
        return year, int(n.group(1))
    q = re.search(r"quý (iv|iii|ii|i)\b", t)
    if q:
        return year, QUARTER_END[q.group(1)]
    for words, months in sorted(NUMBER_WORDS.items(), key=lambda kv: -len(kv[0])):
        if f"và {words} tháng" in t:
            return year, months
    m = re.search(r"tháng ([a-zà-ỹ ]+?) năm \d{4}", t)
    if m and m.group(1).strip() in MONTH_WORDS:
        return year, MONTH_WORDS[m.group(1).strip()]
    return None


def report_links(listing_html: str) -> list[tuple[str, str]]:
    """(url, title) of each monthly report on a listing page, in page order."""
    out, seen = [], set()
    for href, inner in re.findall(r'<a\s[^>]*href="([^"]+)"[^>]*>(.*?)</a>', listing_html, flags=re.S | re.I):
        title = to_text(inner)
        if not title.lower().startswith("báo cáo tình hình kinh tế") or href in seen:
            continue
        if period_of_title(title):
            seen.add(href)
            out.append((href, title))
    return out


def published_on(page_html: str) -> date | None:
    m = re.search(r"Ngày đăng:\s*(?:<[^>]+>\s*)*(\d{1,2})/(\d{1,2})/(\d{4})", page_html)
    return date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else None


def page_title(page_html: str) -> str:
    m = re.search(r"<h1[^>]*>(.*?)</h1>", page_html, flags=re.S | re.I) or \
        re.search(r"<title>(.*?)</title>", page_html, flags=re.S | re.I)
    return to_text(m.group(1)) if m else ""


def trade_section(text: str) -> str | None:
    """The plain text of the goods trade part, up to the next lettered part."""
    start = re.search(r"\b[a-đ]\)\s*Xuất,? nhập khẩu hàng hóa", text)
    if not start:
        start = re.search(r"Xuất,? nhập khẩu hàng hóa", text)
    if not start:
        return None
    rest = text[start.end():]
    end = re.search(r"\s[a-đ]\)\s+[A-ZĐÀ-Ỹ]", rest)
    return rest[: end.start()] if end else rest[:6000]


def _sentence(text: str, pos: int) -> str:
    """The sentence around a match, for the evidence quote (300 characters at most)."""
    a = text.rfind(". ", 0, pos) + 2 if text.rfind(". ", 0, pos) >= 0 else 0
    b = text.find(". ", pos)
    s = text[a: b + 1 if b >= 0 else len(text)].strip()
    return s if len(s) <= 300 else s[:297] + "..."


def parse_report(page_html: str, *,  # noqa: C901 - to be split
                 year: int, month: int) -> tuple[list[TradePoint], list[dict[str, Any]]]:
    """Trade points from one report page. Returns (points, skipped)."""
    skipped: list[dict[str, Any]] = []
    body = page_html
    m = re.search(r"<article\b.*?</article>", page_html, flags=re.S | re.I)
    if m:
        body = m.group(0)
    sec = trade_section(to_text(body))
    if sec is None:
        return [], [{"reason": "trade_section_not_found"}]

    # Exports run from their sub-heading to the imports' sub-heading; imports from there to
    # the paragraph on markets. The sub-heading reads "Kim ngạch xuất khẩu hàng hóa" in some
    # months (11/2026) and "Xuất khẩu hàng hóa" in others (10/2026); both start with a capital,
    # unlike the same words inside a sentence.
    def heading(word: str) -> int:
        h = re.search(rf"(?:Kim ngạch {word}|{word[0].upper()}{word[1:]}) hàng hóa", sec)
        return h.start() if h else -1

    xi = heading("xuất khẩu")
    mi = heading("nhập khẩu")
    ki = sec.find("Về thị trường")
    parts = {
        "X": sec[xi:mi] if 0 <= xi < mi else "",
        "M": sec[mi:ki if ki > mi else len(sec)] if mi >= 0 else "",
    }
    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    ytd_start = date(year, 1, 1)
    ref = f"{year}-{month:02d}"
    points: list[TradePoint] = []

    def add(flow: str, partner: tuple[str, str], value: str, start: date, dims: dict[str, Any],
            text: str, pos: int, what: str) -> None:
        points.append(TradePoint(
            reporter=VNM, partner=partner, flow_code=flow, commodity=TOTAL,
            period_start=start, period_end=last, frequency="M", value_usd=billion_usd(value),
            reference_period=ref, dimensions=dims, is_preliminary=True,
            locator={"section": "Xuất, nhập khẩu hàng hóa", "figure": what, "quote": _sentence(text, pos)},
        ))

    for flow, part in parts.items():
        word = "xuất khẩu" if flow == "X" else "nhập khẩu"
        if not part:
            skipped.append({"reason": "paragraph_not_found", "flow": flow})
            continue
        title = f"{word[0].upper()}{word[1:]} hàng hóa"
        mm = re.match(rf"(?:{title}\s*[:+]\s*)?(?:Kim ngạch {word} hàng hóa|{title})\s+(?:tháng [^,.]*?\s+)?"
                      rf"(?:ước\s+)?(?:tính\s+)?đạt\s+(?:khoảng\s+)?{NUM} tỷ USD", part)
        if mm:
            add(flow, WORLD, mm.group(1), first, {}, part, mm.start(), f"{word} tháng")
        else:
            skipped.append({"reason": "figure_not_found", "flow": flow, "figure": "month"})
        ytd = re.search(rf"Tính chung [^,]*?,\s*(?:kim ngạch )?{word} hàng hóa\s+(?:ước\s+)?(?:tính\s+)?đạt\s+"
                        rf"(?:khoảng\s+)?{NUM} tỷ USD", part)
        if ytd:
            add(flow, WORLD, ytd.group(1), ytd_start, {"ytd_months": month}, part, ytd.start(),
                f"{word} cộng dồn")
            for owner, pat in (("domestic", r"khu vực kinh tế trong nước\s+(?:ước\s+)?đạt\s+" + NUM + " tỷ USD"),
                               ("fdi", r"khu vực có vốn đầu tư nước ngoài(?:\s*\([^)]*\))?\s+(?:ước\s+)?đạt\s+"
                                + NUM + " tỷ USD")):
                o = re.compile(pat).search(part, ytd.end())
                if o:
                    add(flow, WORLD, o.group(1), ytd_start, {"ytd_months": month, "ownership": owner},
                        part, o.start(), f"{word} cộng dồn, khu vực {owner}")
        elif month > 1:
            skipped.append({"reason": "figure_not_found", "flow": flow, "figure": "ytd"})

    markets = sec[ki:] if ki >= 0 else ""
    for flow, word in (("X", "xuất khẩu"), ("M", "nhập khẩu")):
        mk = re.search(rf"([A-ZĐÀ-Ỹ][^.,;]{{1,30}}?) là thị trường {word} lớn nhất[^.]*?đạt\s+{NUM} tỷ USD", markets)
        if not mk:
            continue
        name = mk.group(1).strip()
        iso = COUNTRY_ISO3.get(name.lower())
        if not iso:
            skipped.append({"reason": "unknown_country_name", "name": name, "flow": flow})
            continue
        add(flow, ("ISO3166", iso), mk.group(2), ytd_start, {"ytd_months": month}, markets, mk.start(),
            f"thị trường {word} lớn nhất")
    return points, skipped


_RETAIL = r"[Tt]ổng mức bán lẻ hàng hóa và doanh thu dịch vụ tiêu dùng(?: theo giá hiện hành)?"
_GROWTH = r"[^.]*?tăng (\d+(?:,\d+)?)% so với (?:cùng kỳ )?năm (?:trước|\d{4})"
# (indicator, what one printed unit is, sentence of the month, sentence of the year to date)
SERVICES = [
    ("RETAIL_SERVICES_REVENUE", 1000, _RETAIL + rf" tháng [^.]*?đạt {NUM} nghìn tỷ đồng",
     rf"Tính chung [^.]*?, {_RETAIL}[^.]*? đạt {NUM} nghìn tỷ đồng"),
    ("RETAIL_SERVICES_GROWTH", 1, _RETAIL + rf" tháng [^.]*?đạt [\d.,]+ nghìn tỷ đồng{_GROWTH}",
     rf"Tính chung [^.]*?, {_RETAIL}[^.]*? đạt [\d.,]+ nghìn tỷ đồng{_GROWTH}"),
    ("FREIGHT_TONNES", 10**6, rf"Vận tải hàng hóa tháng [^.]*? đạt {NUM} triệu tấn",
     rf"Tính chung [^.]*?, vận tải hàng hóa [^.]*?đạt {NUM} triệu tấn"),
]


def parse_services(page_html: str, *, year: int, month: int) -> tuple[list[IndicatorPoint], list[dict[str, Any]]]:
    """Retail sales and freight of the month and of the year to date; in January the two are one. In December, NSO gives
    freight for the quarter only."""
    text, points, skipped = to_text(page_html), [], []
    last = date(year, month, calendar.monthrange(year, month)[1])
    for code, times, *sentences in SERVICES:
        starts = [date(year, month, 1), date(year, 1, 1)][:1 if month == 1 else 2]
        for start, sentence in zip(starts, sentences, strict=False):
            if not (m := re.search(sentence, text)):
                skipped.append({"reason": "figure_not_found", "indicator": code, "from": start.isoformat()})
                continue
            points.append(IndicatorPoint(
                indicator=("code", code), geo=VNM, period_start=start, period_end=last, frequency="M",
                value=vn_number(m.group(1)) * times, reference_period=f"{year}-{month:02d}",
                locator={"quote": _sentence(text, m.start(1))}))
    return points, skipped


class MonthlyReportConnector:
    def fetch(self, ctx: FetchContext, http: HttpClient) -> Iterator[RawRecord]:
        cfg = ctx.config
        urls = list(cfg.get("urls") or [])
        if not urls:
            listing = http.get(cfg.get("listing_url", LISTING_URL)).body.decode("utf-8", "replace")
            urls = [u for u, _ in report_links(listing)][: int(cfg.get("refetch_periods", 2))]
        for url in urls:
            resp = http.get(url)
            page = resp.body.decode("utf-8", "replace")
            period = period_of_title(page_title(page))
            label = f"{period[0]}-{period[1]:02d}" if period else None
            yield RawRecord(
                source_url=url, fetched_at=datetime.now(UTC), content_type="text/html",
                payload=resp.body, file_name=f"nso_ktxh_{label or 'unknown'}.html", http_status=resp.status,
                release=Release(published_on(page), label, is_preliminary=True),
                meta={"year": period[0] if period else None, "month": period[1] if period else None},
            )

    def parse(self, record: RawRecord) -> ParsedBatch:
        out = ParsedBatch()
        if not record.meta.get("year"):
            out.skipped.append({"reason": "report_month_unknown", "url": record.source_url})
            return out
        points, skipped = parse_report(record.payload.decode("utf-8", "replace"),
                                       year=record.meta["year"], month=record.meta["month"])
        out.trades.extend(points)
        out.indicators, not_found = parse_services(record.payload.decode("utf-8", "replace"),
                                                   year=record.meta["year"], month=record.meta["month"])
        out.skipped.extend([*skipped, *not_found])
        return out

    def get_next_cursor(self, ctx: FetchContext, fetched: list[RawRecord]) -> dict[str, Any]:
        labels = sorted(r.release.period_label for r in fetched if r.release and r.release.period_label)
        return {"latest_report": labels[-1]} if labels else dict(ctx.cursor or {})
