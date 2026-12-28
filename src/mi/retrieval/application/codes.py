"""The codes behind the words of a question: "dệt may sang Nhật Bản" -> TEXTILES, JPN."""
from __future__ import annotations

import re
from typing import Any

from mi.retrieval.application.ports import NameReader

# Everyday words for what the Customs tables call something else.
OTHER_NAMES = {
    "commodity": {
        "ELECTRONICS": ["điện tử", "máy tính"], "PEPPER": ["hồ tiêu"], "CARS": ["ô tô"], "TOTAL": ["tổng kim ngạch"],
        "TEXTILES": ["quần áo"], "WOOD": ["đồ gỗ"],
    },
    "partner": {
        "USA": ["Mỹ"], "AUS": ["Úc", "Australia"], "CAN": ["Canada"], "SGP": ["Singapore"], "MYS": ["Malaysia"],
        "IDN": ["Indonesia"], "BRA": ["Brazil"], "ARG": ["Argentina"], "ISR": ["Israel"], "MEX": ["Mexico"],
        "NZL": ["New Zealand"], "MMR": ["Myanmar"], "TUR": ["Türkiye"], "ARE": ["UAE"], "SAU": ["Ả Rập Xê Út"],
        "WLD": ["cả nước", "thế giới"],
    },
}
# Customs names carry words that people leave out: "Hàng dệt, may", "Điện thoại các loại và linh kiện".
_PADDING = re.compile(r"^hàng | các loại\b.*$| nguyên chiếc.*$| và (?:các )?(?:sản phẩm|linh kiện|nguyên liệu)\b.*$",
                      re.I)


def find_codes(reader: NameReader, text: str) -> dict[str, list[dict[str, Any]]]:
    """Customs commodity groups and partner countries that the text names, in the order it names them. A longer name
    hides a shorter one inside it."""
    question = _plain(text)
    found = {kind: _found(question, rows) for kind, rows in reader.names().items()}
    return {"commodities": found["commodity"], "partners": found["partner"]}


def _found(question: str, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    spans = [(m.start(), m.end(), row) for row in rows for name in _names(row)
             for m in _pattern(name, row["kind"]).finditer(question)]
    kept: dict[str, dict[str, Any]] = {}
    for start, end, row in sorted(spans, key=lambda s: s[0]):
        inside = any(a <= start and end <= b and b - a > end - start for a, b, _ in spans)
        if not inside:
            kept.setdefault(row["code"], {"code": row["code"], "name": row["name"], "matched": question[start:end]})
    return list(kept.values())


def _names(row: dict[str, Any]) -> set[str]:
    full = _plain(row["name"])
    return {full, _PADDING.sub("", full), row["code"], *map(_plain, OTHER_NAMES[row["kind"]].get(row["code"], []))}


def _pattern(name: str, kind: str) -> re.Pattern[str]:
    # "Nga", "Anh", "Ý" only as written: in lower case they are ordinary words.
    as_written = kind == "partner" and " " not in name
    return re.compile(rf"(?<!\w){re.escape(name)}(?!\w)", 0 if as_written else re.I)


def _plain(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())
