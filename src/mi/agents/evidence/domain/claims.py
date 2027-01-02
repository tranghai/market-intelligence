"""One statement of an answer, and the check that every number in it is backed.

The check reads the finished sentence, so it holds whoever wrote it, code or a model."""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal

from mi.agents.evidence.domain.facts import Fact, Unit

# How numbers are written in an answer: (unit of the fact, how many of it one written unit is).
_WRITTEN: dict[str, tuple[Unit, int]] = {
    "tỷ USD": ("USD", 10**9), "triệu USD": ("USD", 10**6), "USD/tấn": ("USD/tonne", 1), "USD": ("USD", 1),
    "triệu tấn": ("kg", 10**9), "nghìn tấn": ("kg", 10**6), "tấn": ("kg", 10**3), "chiếc": ("piece", 1),
    "%": ("%", 1),
}
_UP, _DOWN = ("tăng", "cao hơn"), ("giảm", "thấp hơn")
_NUMBER = re.compile(r"(?:(?P<way>tăng|giảm|cao hơn|thấp hơn)\s+)?(?P<number>\d+(?:[.,]\d+)*)(?:\s*(?P<unit>"
                     + "|".join(re.escape(u) for u in _WRITTEN) + r")(?!\w))?")

# Words that give a reason. The figures say what changed, never why.
_CAUSE = re.compile(r"(?<!\w)(?:do|vì|nhờ|bởi|khiến|nguyên nhân|dẫn đến|kéo theo)(?!\w)", re.I)
# "Nội dung này không có trong các dữ liệu hiện có": a remark on the passages, which answers nothing.
_LACKING = re.compile(r"(?:không|chưa) (?:có|nằm|được nêu|thấy|tìm thấy) (?:ở |trong )(?:các |những )?"
                      r"(?:dữ liệu|tài liệu|văn bản (?:hiện có|đã cho)|đoạn|trích đoạn)"
                      r"|(?:không|chưa) có (?:số liệu|dữ liệu)|(?:không|chưa) đủ để trả lời", re.I)


@dataclass(frozen=True)
class Claim:
    text: str
    facts: tuple[Fact, ...]
    names: tuple[str, ...] = ()       # names from the data that the text repeats; numbers in them are no figures
    caveat: str = ""                  # what to say wherever its figures are repeated
    part: str = ""                    # the part of the question it answers; an answer needs a claim for each part


@dataclass(frozen=True)
class Sentence:
    """A sentence a model wrote, and the claims or passages it says it rests on, counted from 1."""
    text: str
    claims: tuple[int, ...]


@dataclass(frozen=True)
class Draft:
    """What a model wrote from passages."""
    sentences: tuple[Sentence, ...]
    missing: str = ""                 # the part of the question that the passages do not answer, in its words


def write(fact: Fact) -> str:
    """The number the way answers print it. The sign is left to the words "tăng" and "giảm"."""
    unit, digits = {"USD": ("tỷ USD", 2) if abs(fact.value) >= 10**10 else ("triệu USD", 1),
                    "kg": ("nghìn tấn", 1), "USD/tonne": ("USD/tấn", 0), "piece": ("chiếc", 0),
                    "%": ("%", 1), "share": ("%", 1)}[fact.unit]
    text = f"{abs(fact.value) / _WRITTEN[unit][1]:,.{digits}f}".translate(str.maketrans(",.", ".,"))
    return text + ("%" if unit == "%" else f" {unit}")


def unbacked(claim: Claim) -> list[str]:
    """The numbers in the text that no fact of the claim supports, as written."""
    text = claim.text
    for name in claim.names:
        text = text.replace(name, "")
    return [m[0].strip() for m in _NUMBER.finditer(text) if not _is_backed(m, claim.facts)]


def causes(text: str) -> list[str]:
    """The words in the text that give a reason."""
    return _CAUSE.findall(text)


def says_what_is_missing(text: str) -> bool:
    return _LACKING.search(text) is not None


def _is_backed(m: re.Match[str], facts: tuple[Fact, ...]) -> bool:
    if m["unit"] is None:
        return m["number"] in {str(n) for f in facts for p in f.periods for n in (p.start.year, p.end.month, p.months)}
    unit, size = _WRITTEN[m["unit"]]
    number = Decimal(m["number"].replace(".", "").replace(",", "."))
    rounding = Decimal(size) / 2 * Decimal(10) ** min(number.as_tuple().exponent, 0)
    sign = 1 if m["way"] in _UP else -1 if m["way"] in _DOWN else None
    return any((f.unit == unit or f.unit == "share" and unit == "%" and sign is None)
               and abs(abs(f.value) - number * size) <= rounding
               and (sign is None or f.value * sign >= 0) for f in facts)
