"""Passages of legal texts, and the check that a sentence says only what is written in the ones it names."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from mi.shared.domain.legal import agreements_in, doc_numbers_in

_SHORT_NUMBER = re.compile(r"thông tư\s+(?:số\s+)?(\d{1,3})/(\d{4})(?![/\d])", re.I)
_AGREEMENT = re.compile(r"\b(?:[A-Z]{1,6}FTA|ATIGA|AJCEP|VJEPA|CEPA)\b")
_PART = re.compile(r"\b(điều|khoản|chương|phụ lục|điểm|mẫu)\s+(\d+[a-zđ]?|[IVX]+[a-z]?|[a-zđ])(?!\w)", re.I)
# "Không có cơ chế tự chứng nhận" needs a text that says so: a passage that does not mention it is no proof.
_DENIAL = re.compile(r"không (?:có|cho phép|áp dụng) "
                     r"(?:cơ chế|chế độ|quy định|hình thức|yêu cầu|điều khoản|tự chứng nhận)", re.I)
_BELOW = re.compile(r"dưới\s+(\d+(?:\.\d{3})*)", re.I)
_OVERVIEW = re.compile(r"(?:nội dung|cơ chế)(?: chính)? (?:nào|gì)", re.I)
_PROOF = re.compile(r"chứng từ|C/O|chứng nhận xuất xứ", re.I)
# What a circular on rules of origin is made of, in the words of its headings. A search for the whole question finds
# only its opening articles.
_CHAPTERS = ("Hàng hóa có xuất xứ", "Cộng gộp", "De Minimis", "Vận chuyển trực tiếp",
             "Quy định riêng đối với hàng dệt may", "Chứng nhận xuất xứ hàng hóa")
_CERTIFICATION = "Quy định chung về cơ chế chứng nhận xuất xứ hàng hóa"
_FORMS = "Mẫu C/O quy định tại phụ lục ban hành kèm theo Thông tư"
_REPLACED = re.compile(r"(?:bãi bỏ|thay thế) (phụ lục [IVX]+)\b[^\n]*?thông tư số (\d+/\d{4}/TT-BCT)[^\n]*?"
                       r"bằng (phụ lục [IVX]+)\b", re.I)
_POINT = re.compile(r"^\s*([a-zđ])\)", re.M | re.I)
_ANNEX_FILE = re.compile(r"PhuLuc[ _]?(\d)(?!\d)")
_ROMAN = ("", "I", "II", "III", "IV", "V", "VI", "VII", "VIII", "IX")
_DATE = re.compile(r"(\d{1,2})/(\d{1,2})/(\d{4})|ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})", re.I)
# A number counts with its unit: "10 tháng" is not backed by "10%", nor "23,5 triệu" by "23,5 tỷ".
_NUMBER = re.compile(r"(\d+(?:\.\d{3})*(?:,\d+)?)"
                     r"(?:\s*(%|tháng|ngày|năm|giờ|EUR|USD|kg|nghìn|triệu|tỷ|tỉ|tấn)(?!\w))?", re.I)


@dataclass(frozen=True)
class Passage:
    evidence_id: str
    doc_number: str | None
    title: str
    section: str
    text: str
    status: str | None = None         # in_force, not_yet or expired on the day asked about; None: not a legal text
    effective_from: date | None = None
    in_force_until: date | None = None      # the day another text took its place
    repealed_by: tuple[str, ...] = ()
    amended_by: tuple[str, ...] = ()


@dataclass(frozen=True)
class Lookup:
    """A search in the texts of one agreement, or in one text."""
    query: str
    agreement: str | None = None
    document: str | None = None


def title_with_annex(title: str, file_title: str) -> str:
    """An annex kept in a file of its own does not say in every passage which annex it is; the name of its file does."""
    annex = _ANNEX_FILE.search(file_title)
    return f"{title}, Phụ lục {_ROMAN[int(annex[1])]}" if annex else title


def with_full_numbers(question: str) -> str:
    """The question, with "Thông tư 11/2020" also given as 11/2020/TT-BCT, the way the register writes it."""
    full = [f"{int(n):02d}/{year}/TT-BCT" for n, year in _SHORT_NUMBER.findall(question)]
    return " ".join([question, *(f"({n})" for n in full if n not in question)])


def lookups_beside(question: str, passages: list[Passage]) -> list[Lookup]:
    """What to search for besides the question itself, because the words of the question do not lead there: the chapters
    of a text, how origin is certified, and which annexes of the texts found have been replaced."""
    texts, named = documents_named(question), names_in(question)
    whole_text = len(texts) == 1 and _OVERVIEW.search(question)
    chapters = [Lookup(c, document=texts[0]) for c in _CHAPTERS] if whole_text else []
    proof = [Lookup(q, agreement=a) for a in agreements_in(question) for q in (_CERTIFICATION, _FORMS)]
    amended = {p.doc_number: agreements_in(p.title) for p in passages if p.amended_by}
    replaced = [Lookup(f"Bãi bỏ, thay thế phụ lục ban hành kèm theo Thông tư số {number}", (about or [None])[0])
                for number, about in amended.items() if not named or named & {number, *about}]
    return chapters + (proof if _PROOF.search(question) else []) + replaced


def replaced_annexes(sentence: str, passages: list[Passage]) -> list[str]:
    """Annexes the sentence cites that another text has replaced since, unless it names that text."""
    named, cited = documents_named(sentence), _parts(sentence)
    return [f"{old} của {number} đã được thay bằng {new} của {p.doc_number}"
            for p in passages for old, number, new in _REPLACED.findall(p.text)
            if number in named and old.lower() in cited and p.doc_number not in (None, *named)]


def documents_named(question: str) -> list[str]:
    return doc_numbers_in(with_full_numbers(question))


def names_in(question: str) -> set[str]:
    """The agreements and documents a question names."""
    return {*documents_named(question), *agreements_in(question), *_AGREEMENT.findall(question)}


def agreements_without_text(question: str, passages: list[Passage]) -> list[str]:
    """Agreements the question names that no passage is about: unknown, not loaded, or without a text on that day."""
    return [name for name in dict.fromkeys([*agreements_in(question), *_AGREEMENT.findall(question)])
            if not any(name in p.text or name in p.title for p in passages)]


def agreements_not_in(sentence: str, passages: list[Passage]) -> list[str]:
    """Agreements the sentence speaks about although none of the passages is about them."""
    return [name for name in agreements_in(sentence) if not any(name in p.title or name in p.text for p in passages)]


def denials_not_in(sentence: str, passages: list[Passage]) -> list[str]:
    """Statements that something does not exist which none of the passages makes."""
    written = " ".join(p.text for p in passages).lower()
    return [denial for denial in _DENIAL.findall(sentence) if denial.lower() not in written]


def loosened_limits(sentence: str, passages: list[Passage]) -> list[str]:
    """ "Dưới 6.000" where the passages say "không quá 6.000", which also allows 6.000 itself."""
    written = re.sub(r"\s+", " ", " ".join(p.text for p in passages)).lower()
    return [f"dưới {n} (văn bản ghi: không quá {n})" for n in _BELOW.findall(sentence)
            if f"dưới {n}" not in written and f"không quá {n}" in written]


def describe_status(p: Passage) -> str | None:
    """What the register says about the text, in one line."""
    if p.doc_number is None or p.status is None:
        return None
    begins, ends = (f" {word} {d:%d/%m/%Y}" if d else "" for word, d in
                    (("từ", p.effective_from), ("từ" if p.status == "expired" else "đến trước", p.in_force_until)))
    status = {"expired": f"đã hết hiệu lực{ends}", "not_yet": f"chưa có hiệu lực, áp dụng{begins}",
              "in_force": f"có hiệu lực{begins}{ends}"}.get(p.status, "chưa rõ hiệu lực")
    amended = f"; được sửa đổi bởi {', '.join(p.amended_by)}" if p.amended_by else ""
    return f"{p.doc_number} {status}" + amended + (f"; thay bằng {', '.join(p.repealed_by)}" if p.repealed_by else "")


def not_written(sentence: str, passages: list[Passage], given: str) -> list[str]:
    """Document numbers, articles and figures in the sentence that no passage has, nor the text that was given."""
    source = " ".join([with_full_numbers(given), *(_all_text(p) for p in passages)])
    documents = [n for n in documents_named(sentence) if n not in doc_numbers_in(source)]
    known_parts, known_dates, known_figures = set(_parts(source)), _dates(source), _figures(source)
    known_parts |= {f"điểm {letter}".lower() for letter in _POINT.findall(source)}           # written "e) Phụ lục V"
    known_parts |= {name[:-1] for name in known_parts if re.search(r"[ivx][ab]$", name)}      # Phụ lục IIIa, IIIb
    parts = [name for name in _parts(sentence) if name not in known_parts]
    dates = [f"{d}/{m}/{y}" for d, m, y in _dates(sentence) if (d, m, y) not in known_dates]
    return documents + parts + dates + [f for f in _figures(_DATE.sub(" ", sentence)) if f not in known_figures]


def _all_text(p: Passage) -> str:
    return " ".join([p.title, p.section, p.text, p.doc_number or "", describe_status(p) or ""])


def _parts(text: str) -> list[str]:
    return [f"{kind} {number}".lower() for kind, number in _PART.findall(text)]


def _dates(text: str) -> list[tuple[int, ...]]:
    return [tuple(int(part) for part in found if part) for found in _DATE.findall(text)]


def _figures(text: str) -> list[str]:
    """Every number, and every number with a unit also together with it."""
    found = [(n.replace(".", "").lstrip("0"), unit.lower().replace("tỉ", "tỷ")) for n, unit in _NUMBER.findall(text)]
    return [n for n, _ in found] + [f"{n} {unit}" for n, unit in found if unit]

