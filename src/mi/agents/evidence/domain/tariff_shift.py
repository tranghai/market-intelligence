"""Whether a sentence calls a rule of origin a change of tariff classification that the text does not ask for.

"Sử dụng nguyên liệu từ bất kỳ Nhóm nào để sản xuất" lets a maker use materials of every heading, that of the product
too, so nothing has to change (Circular 14/2026/TT-BCT, Annex I, note 3.4 b). Only with "ngoại trừ Nhóm của sản phẩm" is
it a change of heading, CTH (note 3.4 a)."""
from __future__ import annotations

import re

from mi.agents.evidence.domain.passages import Passage

_CODES = {"CC": "Chương", "CTH": "Nhóm", "CTSH": "Phân nhóm"}
_CODE = re.compile(r"\b(?:CC|CTH|CTSH)\b")
_LEVELS = {"chương": "Chương", "nhóm": "Nhóm", "phân nhóm": "Phân nhóm", "2 số": "Chương", "4 số": "Nhóm",
           "6 số": "Phân nhóm"}
_LEVEL = r"(?P<level>phân nhóm|nhóm|chương|[246] số)"
_CHANGE = re.compile(rf"(?:chuyển|thay) đổi (?:(?:về )?(?:mã|phân loại)(?: số)?(?: HS| thuế quan| hàng hóa)*)?"
                     rf"(?:\s*(?:ở|sang|từ|trong|cấp|cấp độ)\b)*\s*{_LEVEL}", re.I)
_CHANGE_OF_CODE = re.compile(r"(?:chuyển|thay) đổi (?:về )?(?:mã|phân loại)(?: số)? (?:HS|thuế quan|hàng hóa)", re.I)
_FROM_ANOTHER = re.compile(rf"(?:bất kỳ {_LEVEL} (?:nào )?khác|ngoại trừ (?P<own>phân nhóm|nhóm|chương))", re.I)
_ANY_HEADING = re.compile(r"bất kỳ (?:phân nhóm|nhóm|chương) nào(?! khác)", re.I)
_EXCEPT = re.compile(r"\btrừ\b", re.I)
_DENIED = re.compile(r"không (?:cần|phải|yêu cầu|đòi hỏi|bắt buộc|áp dụng)(?: (?:là|có|phải|tiêu chí))*\s*$", re.I)
_SOME = "mã HS"                       # a change of classification, at no level in particular


def shifts_not_in(sentence: str, passages: list[Passage], given: str) -> list[str]:
    said = _changes(sentence)
    if said and _ANY_HEADING.search(sentence) and not _EXCEPT.search(sentence):
        return ["“bất kỳ Nhóm nào” gồm cả Nhóm của chính sản phẩm, nên không phải chuyển đổi mã HS (CC, CTH, CTSH)"]
    written = _changes("\n".join([given, *(f"{p.section}\n{p.text}" for p in passages)]))
    return [f"chuyển đổi {level}" for level in sorted(said - written) if level != _SOME or not written]


def _changes(text: str) -> set[str]:
    """The levels at which the text speaks of a change."""
    found = {_CODES[m[0]] for m in _CODE.finditer(text)}
    for m in [*_CHANGE.finditer(text), *_FROM_ANOTHER.finditer(text)]:
        if not _DENIED.search(text[:m.start()]):
            found.add(_LEVELS[(m["level"] or m["own"]).lower()])
    if not found and (m := _CHANGE_OF_CODE.search(text)) and not _DENIED.search(text[:m.start()]):
        found.add(_SOME)
    return found
