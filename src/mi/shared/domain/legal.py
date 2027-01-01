"""Legal texts: their numbers, the register of what is in force, and the agreements a question names."""
from __future__ import annotations

import re
from datetime import date
from pathlib import PurePath
from typing import Any

DOC_NUMBER = re.compile(r"^\d{1,4}/\d{4}/[A-ZĐ]{2,}(?:-[A-ZĐ]{2,})+$")
RELATIONS = {"amends", "repeals", "corrects", "consolidates"}
NOT_IN_FORCE = ("expired", "not_yet")

_NUMBER_IN_TEXT = re.compile(
    r"S[ốỐ]\s*(?:hiệu)?\s*:?\s*(\d{1,4})\s*/\s*(\d{4})\s*/\s*([A-ZĐ]{2,}(?:\s*-\s*[A-ZĐ]{2,})+)")
_NUMBER_IN_NAME = re.compile(
    r"(?<!\d)(\d{1,4})[-_.](\d{4})[-_.]?((?:TT|NĐ|ND|QĐ|QD|TTLT)[-_][A-ZĐ]{2,}(?:[-_][A-ZĐ]{2,})*)", re.IGNORECASE)
_NUMBER_IN_QUESTION = re.compile(r"\b(\d{1,4})/(\d{4})/([A-ZĐ]{2,}(?:-[A-ZĐ]{2,})+)")
# The agreements with texts in the register, and the certificate of origin that belongs to one agreement alone.
AGREEMENTS = ("EVFTA", "CPTPP", "RCEP", "UKVFTA", "ATIGA", "ACFTA", "AKFTA", "VKFTA", "AJCEP", "VJEPA", "CEPA",
              "AANZFTA")
_FORMS = {"D": "ATIGA", "E": "ACFTA", "AK": "AKFTA", "VK": "VKFTA", "KV": "VKFTA", "AJ": "AJCEP", "VJ": "VJEPA",
          "UAE-VN": "CEPA", "AANZ": "AANZFTA"}
_NAMED = re.compile(rf"\b(?:(?P<name>{'|'.join(AGREEMENTS)})|(?:mẫu|form)\s+(?P<form>{'|'.join(_FORMS)}))\b",
                    re.IGNORECASE)

_HS_CODE = re.compile(r"\d\d\.?\d\d(?:\.?\d\d){0,2}")
_HS_NAMED = re.compile(rf"\b(?:HS|nhóm)\b[\s:(]*(?:(?:mã|số|code)\s*)?"
                       rf"((?:{_HS_CODE.pattern}(?!\d)(?:\s*(?:,|và|-|–)\s*)?)+)", re.I)


def _number(no: str, year: str, body: str) -> str:
    return f"{int(no):02d}/{year}/{body}"


def doc_number_of(text: str, file_name: str) -> str | None:
    """The legal text's number, e.g. 14/2026/TT-BCT: from "Số: 14/2026/TT-BCT" near the top of
    the text, else from a file name like EVFTA_14-2026_TT-BCT.pdf."""
    m = _NUMBER_IN_TEXT.search(text[:4000])
    if m:
        return _number(m.group(1), m.group(2), re.sub(r"\s+", "", m.group(3)))
    m = _NUMBER_IN_NAME.search(PurePath(file_name).stem)
    if m:
        return _number(m.group(1), m.group(2), m.group(3).upper().replace("_", "-"))
    return None


def doc_numbers_in(question: str) -> list[str]:
    return list(dict.fromkeys(_number(*m) for m in _NUMBER_IN_QUESTION.findall(question)))


def agreements_in(question: str) -> list[str]:
    """The trade agreements a question names, by name or by their certificate ("C/O mẫu E"), in that order."""
    return list(dict.fromkeys(m["name"].upper() if m["name"] else _FORMS[m["form"].upper()]
                              for m in _NAMED.finditer(question)))


def hs_codes_in(question: str) -> list[str]:
    """The HS codes a question names after "HS" or "Nhóm", as digits: "mã HS 0901, 2101.11" -> 0901, 210111."""
    return list(dict.fromkeys(code.replace(".", "") for listed in _HS_NAMED.findall(question)
                              for code in _HS_CODE.findall(listed)))


def relation_seen_from(doc_number: str, from_doc: str, relation: str, to_doc: str) -> tuple[str, str]:
    """(the other text, why it matters) for a relation that has doc_number on one side."""
    if from_doc == doc_number:
        return to_doc, f"{relation.removesuffix('s')}ed by {doc_number}"
    return from_doc, f"{relation} {doc_number}"


def check_register(texts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The register's entries as given, or ValueError naming the first mistake."""
    seen: set[str] = set()
    for t in texts:
        n = t.get("doc_number", "")
        if not DOC_NUMBER.match(n):
            raise ValueError(f"bad doc_number {n!r}")
        if n in seen:
            raise ValueError(f"{n} listed twice")
        seen.add(n)
        if not t.get("title"):
            raise ValueError(f"{n}: title missing")
        for d in ("issued_on", "effective_from", "effective_to"):
            if t.get(d) is not None and not isinstance(t[d], date):
                raise ValueError(f"{n}: {d} must be a date like 2026-05-10")
        for r in t.get("relations") or []:
            if r.get("relation") not in RELATIONS or not DOC_NUMBER.match(r.get("to_doc", "")):
                raise ValueError(f"{n}: bad relation {r}")
    return texts
