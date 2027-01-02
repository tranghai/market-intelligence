"""Whether an amount in a sentence still measures what it measures in the passage: "EU chiếm 40,8%" does not prove "tăng
40,8%", and a figure of 11 months is no figure of the year.

Only what both sides say counts. A passage that does not tell, or tells it in two ways, is no reason to refuse."""
from __future__ import annotations

import re
from dataclasses import dataclass

from mi.agents.evidence.domain.clauses import AMOUNT, clauses
from mi.agents.evidence.domain.passages import Passage

_WAYS = {"tăng": "mức tăng", "giảm": "mức giảm", "chiếm": "tỷ trọng", "tỷ trọng": "tỷ trọng"}
# After "tăng lên 40%" or "tỷ lệ là 40%" the number is where it stands, not by how much it moved.
_WAY = re.compile(r"\b(?:tăng|giảm|chiếm|tỷ trọng|đạt|còn|lên|xuống|là|từ|ở mức)\b", re.I)
_PERIOD = re.compile(
    r"(?:\b(?P<first>\d{1,2}) tháng(?! \d| cuối| tới| qua| gần)(?: đầu)?|\b(?:đến|hết) tháng (?P<until>\d{1,2})"
    r"|(?<!ngày \d )(?<!ngày \d\d )\btháng (?P<month>\d{1,2})|\bquý (?P<quarter>I{1,3}|IV|[1-4])\b)"
    r"(?:(?:\s*/\s*|(?: của)? năm )(?P<year>20\d\d))?|(?<!đầu )(?<!cuối )(?<!giữa )\bnăm (?P<whole>20\d\d)", re.I)
# "so với 11 tháng năm 2025" is the period of something else.
_AGAINST = re.compile(r"\b(?:so với|cùng kỳ|từ)(?:\s+(?:cùng kỳ|của|cả|mức|con số|khoảng|gần))*\s*$", re.I)
_PAIR = re.compile(r"\s*(?:và|,|-|đến|với)\s*", re.I)
_ROMAN = {"I": "1", "II": "2", "III": "3", "IV": "4"}


@dataclass(frozen=True)
class _Period:
    span: str
    year: str | None

    def __str__(self) -> str:
        return f"{self.span} năm {self.year}" if self.year else self.span

    def excludes(self, other: _Period) -> bool:
        return self.span != other.span or None not in (self.year, other.year) and self.year != other.year


@dataclass(frozen=True)
class _Measured:
    written: str
    key: tuple[str, str]
    way: str | None                   # of a percentage: growth, fall or share
    period: _Period | None


def mismeasured(sentence: str, passages: list[Passage]) -> list[str]:
    """Amounts that the passages give as another kind of figure or for another period, as "40,8% (đoạn ghi là tỷ trọng,
    không phải mức tăng)"."""
    known = [m for p in passages for m in _measured(p.text)]
    found = []
    for amount in _measured(sentence):
        places = [m for m in known if m.key == amount.key]
        if amount.way and places and all(m.way not in (None, amount.way) for m in places):
            found.append(f"{amount.written} (đoạn ghi là {places[0].way}, không phải {amount.way})")
        if amount.period and places and all(m.period and m.period.excludes(amount.period) for m in places):
            found.append(f"{amount.written} (đoạn ghi cho {places[0].period}, không phải {amount.period})")
    return found


def _measured(text: str) -> list[_Measured]:
    found = []
    for clause in clauses(text):
        periods = [m for m in _PERIOD.finditer(clause) if not _AGAINST.search(clause[:m.start()])]
        for m in AMOUNT.finditer(clause):
            key = m["number"].replace(".", ""), m["unit"].lower().replace("tỉ", "tỷ")
            found.append(_Measured(m[0], key, _way(clause[:m.start()]) if m["unit"] == "%" else None,
                                   _period_of(m, clause, periods)))
    return found


def _way(before: str) -> str | None:
    words = _WAY.findall(before)
    return _WAYS.get(words[-1].lower()) if words else None


def _period_of(amount: re.Match[str], clause: str, periods: list[re.Match[str]]) -> _Period | None:
    """The period named last before the amount, or else the first one after it."""
    before = [p for p in periods if p.end() <= amount.start()]
    if not periods or _AGAINST.search(clause[:amount.start()]):
        return None
    if len(before) > 1 and _PAIR.fullmatch(clause[before[-2].end():before[-1].start()]):
        return None                                    # "tháng 11 và 11 tháng": either
    return _period(before[-1] if before else periods[0])


def _period(m: re.Match[str]) -> _Period:
    if m["whole"]:
        return _Period("cả", m["whole"])
    if months := m["first"] or m["until"]:
        return _Period("cả" if months == "12" else f"{int(months)} tháng", m["year"])
    if m["month"]:
        return _Period(f"tháng {int(m['month'])}", m["year"])
    quarter = m["quarter"].upper()
    return _Period(f"quý {_ROMAN.get(quarter, quarter)}", m["year"])
