"""A question about trade so plain that code can read it whole: a flow, goods and markets by their names, and one year
with a month, its first months, or both.

A model sometimes says that such figures are missing, as for "Kim ngạch nhập khẩu cả nước tháng 2 năm 2025 và 2 tháng
đầu năm 2025 là bao nhiêu?". When no word of the question is left over, nothing in it can be what the data lacks."""
from __future__ import annotations

import re
from collections.abc import Mapping

from mi.agents.figures.domain.trade_question import ALL_GOODS, WORLD, TradePlan

_YEAR = r"(?:\s*/\s*| (?:của )?năm )(?P<year>20\d\d)"
_FIRST_MONTHS = re.compile(rf"\b(?P<number>\d{{1,2}}) tháng(?: đầu)?{_YEAR}", re.I)
_MONTH = re.compile(rf"(?<!\d )\btháng (?P<number>\d{{1,2}}){_YEAR}", re.I)
_WHOLE_YEAR = re.compile(r"\b(?:cả )?năm (?P<year>20\d\d)", re.I)
_FLOW = re.compile(r"\b(xuất|nhập) khẩu\b", re.I)
_OTHER_WORDS = re.compile(r"\b(?:tổng|kim ngạch|trị giá|giá trị|lượng|hàng hóa|Việt Nam|của|sang|trong|và|là|đạt|được|"
                          r"bao nhiêu)\b", re.I)


def plain_plan(question: str, goods: Mapping[str, str], markets: Mapping[str, str],
               this_year: int) -> TradePlan | None:
    """None when a word is left over, which may ask for more, and for a year still to come.
    goods, markets: code to the name the question uses."""
    rest = " ".join(re.sub(r"[^\w\s/]", " ", question).split())
    for name in sorted([*goods.values(), *markets.values()], key=len, reverse=True):
        rest = re.sub(rf"(?:\b(?:từ|sang) )?\b{re.escape(name)}\b", " ", rest, flags=re.I)
    periods = []
    for pattern in (_FIRST_MONTHS, _MONTH, _WHOLE_YEAR):
        periods.append([m.groupdict() for m in pattern.finditer(rest)])
        rest = pattern.sub(" ", rest)
    flows = {word.lower() for word in _FLOW.findall(rest)}
    rest = _OTHER_WORDS.sub(" ", _FLOW.sub(" ", rest))
    first, month, whole = periods
    if rest.strip() or not flows or max(len(first), len(month), len(whole)) > 1 or whole and (first or month):
        return None
    years = {int(p["year"]) for found in periods for p in found}
    if len(years) != 1 or max(years) > this_year:
        return None
    return TradePlan("XM" if len(flows) > 1 else "X" if "xuất" in flows else "M", tuple(goods) or ALL_GOODS[:1],
                     tuple(markets) or WORLD[:1], *years, months=int(first[0]["number"]) if first else None,
                     month=int(month[0]["number"]) if month else None)
