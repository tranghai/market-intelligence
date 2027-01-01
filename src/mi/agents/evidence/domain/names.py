"""Whether an amount in a sentence still belongs to the name it has in the passage: "Robusta 32,0 nghìn tấn; Arabica 8,4
nghìn tấn" does not prove "Robusta 8,4 nghìn tấn", although both the name and the number are written there.

Nobody gives a list of names. The words in front of an amount name it, until other words do. A sentence is refused only
when the passage settles it: the name of the sentence has an amount of its own there, and this amount stands under
another one. A name that the passage writes differently is no reason."""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

from mi.agents.evidence.domain.passages import Passage

_AMOUNT = re.compile(r"(?P<number>\d+(?:[.,]\d+)*)\s*(?P<unit>%|(?:nghìn|triệu|tỷ|tỉ|tấn|kg|USD|EUR)(?!\w))"
                     r"(?:\s*(?:tấn|USD|EUR|đồng|TEU)(?!\w)(?:/tấn)?)?", re.I)
_PIECE = re.compile(rf"(?P<amount>{_AMOUNT.pattern})|(?P<comma>,)|(?P<stop>\.(?=\s|$)|[;:\n•|])"
                    r"|(?P<word>[^\W\d_]+)", re.I)
# After these come how much or how it moved, no longer whose amount it is.
_VERBS = frozenset(("đạt", "tăng", "giảm", "chiếm", "ước", "thu", "lên", "xuống", "gấp"))
_CONNECTING = frozenset(("và", "còn", "trong", "nhưng", "với", "so"))
# Words that name no goods, country or company.
_PLAIN = frozenset((
    "biệt", "bình", "bằng", "bộ", "bởi", "cho", "chung", "chỉ", "chủ", "các", "có", "cùng", "cũng", "cơ", "cả",
    "cộng", "cụ", "cục", "của", "dự", "giai", "giá", "gần", "gồm", "hai", "hay", "hiện", "hoặc", "hàng", "hóa", "hơn",
    "khi", "khiến", "khoảng", "khá", "khác", "không", "khẩu", "khối", "kim", "kinh", "kết", "kể", "kỳ", "loại", "là",
    "lũy", "lượng", "lượt", "lại", "lần", "lẻ", "lớn", "mà", "mại", "mạnh", "mặt", "mỗi", "một", "mới", "mức", "nam",
    "nay", "ngoài", "ngoái", "ngành", "ngày", "người", "ngược", "ngạch", "nhiều", "nhóm", "như", "nhưng", "nhất",
    "nhập", "nhẹ", "nhờ", "những", "nào", "này", "năm", "nước", "nửa", "phần", "phẩm", "qua", "quân", "quý", "ra",
    "riêng", "rất", "rồi", "sang", "sau", "siêu", "so", "suất", "sơ", "sản", "số", "theo", "tháng", "thêm", "thì",
    "thương", "thấp", "thế", "thị", "thống", "thời", "thứ", "thực", "tiếp", "toàn", "trong", "trên", "trước",
    "trường", "trị", "trọng", "tuy", "tên", "tình", "tích", "tính", "tương", "tại", "tế", "tệ", "tốc", "tổng", "tới",
    "từ", "từng", "tỷ", "việt", "và", "vào", "vì", "vẫn", "về", "với", "vụ", "xuất", "xếp", "yếu", "đang", "đoạn",
    "đây", "đã", "đó", "được", "đầu", "đến", "đều", "để", "đối", "đồng", "động",
))


@dataclass(frozen=True)
class _Amount:
    written: str                      # with its unit
    key: tuple[str, str]
    name: tuple[str, ...]             # what the words in front of it name
    near: frozenset[str]              # the same and every other word beside it, in lower case


def misnamed(sentence: str, passages: list[Passage]) -> list[str]:
    """Amounts that the passages give to another name, as "8,4 nghìn tấn (đoạn ghi cho cà phê Arabica)"."""
    known = [a for p in passages for a in _amounts(p.text)]
    found = []
    for amount in _amounts(sentence):
        owners = [_owner_instead(amount, place, known) for place in known if place.key == amount.key]
        if owners and all(owners):                     # a passage may hold the same number twice
            found.append(f"{amount.written} (đoạn ghi cho {owners[0]})")
    return found


def _owner_instead(amount: _Amount, place: _Amount, known: list[_Amount]) -> str | None:
    """Whose the amount is at this place of the passage, when it is not what the sentence says."""
    for other in known:
        names = _lower(other.name)
        here, there = place.near - names, names - place.near
        if _lower(place.name) - names - amount.near and amount.near & there and not amount.near & here:
            return " ".join(place.name)
    return None


def _amounts(text: str) -> list[_Amount]:
    found: list[_Amount] = []
    name: tuple[str, ...] = ()
    subject = _Subject()
    for piece in _PIECE.finditer(text):
        if piece["word"]:
            subject.add(piece["word"])
            continue
        if piece["comma"]:
            subject.parts.append([])
            continue
        name = subject.name() or name
        if piece["amount"]:
            key = piece["number"].replace(".", ""), piece["unit"].lower().replace("tỉ", "tỷ")
            near = _lower([*name, *subject.beside, *_right_after(text[piece.end():])])
            found.append(_Amount(piece["amount"], key, name, near))
        subject = _Subject()
    return found


class _Subject:
    """The words between two amounts, up to the verb: "Riêng sang Trung Quốc, cà phê Robusta đạt"."""

    def __init__(self) -> None:
        self.parts: list[list[str]] = [[]]       # between commas
        self.beside: list[str] = []              # every naming word, also those after the verb
        self._is_over = False

    def add(self, word: str) -> None:
        if word.lower() in _VERBS:
            self._is_over = True
        elif word.lower() not in _PLAIN:
            self.beside.append(word)
            if not self._is_over:
                self.parts[-1].append(word)

    def name(self) -> tuple[str, ...]:
        """The part next to the verb. An earlier one ("Với Robusta, lượng đạt") only with a capital letter: it may as
        well be a remark."""
        earlier = [p for p in self.parts if any(w[0].isupper() for w in p[1:] or p)]
        return tuple(dict.fromkeys(self.parts[-1] or (earlier[-1] if earlier else [])))


def _right_after(text: str) -> list[str]:
    """The name in "8,4 nghìn tấn cà phê Arabica và ...": up to the next mark, connecting word, verb or number."""
    words = []
    for token in re.findall(r"[^\W\d_]+|\S", text[:80]):
        if not token.isalpha() or token.lower() in _VERBS | _CONNECTING:
            break
        if token.lower() not in _PLAIN:
            words.append(token)
    return words


def _lower(words: Iterable[str]) -> frozenset[str]:
    return frozenset(w.lower() for w in words)
