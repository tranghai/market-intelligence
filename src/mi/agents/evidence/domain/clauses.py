"""A text in clauses that can be read one at a time, each amount beside the name it belongs to.

"Xuất khẩu sang Nga và Trung Quốc lần lượt đạt 91,1 và 65,7 nghìn tấn" names first and counts afterwards. It becomes
"Xuất khẩu sang Nga đạt 91,1 nghìn tấn" and "Xuất khẩu sang Trung Quốc đạt 65,7 nghìn tấn"."""
from __future__ import annotations

import re

AMOUNT = re.compile(r"(?P<number>\d+(?:[.,]\d+)*)\s*(?P<unit>%|(?:nghìn|triệu|tỷ|tỉ|tấn|kg|USD|EUR)(?!\w))"
                    r"(?:\s*(?:tấn|USD|EUR|đồng|TEU)(?!\w)(?:/tấn)?)?", re.I)
_WRAPPED = re.compile(r"(?<=[^\s.;:!?])[ \t]*\n[ \t]*(?=[a-zà-ỹđ])")      # a PDF breaks its lines inside a sentence
_END = re.compile(r"(?<=[.;])\s+|\n")
_IN_TURN = re.compile(r"lần lượt|tương ứng", re.I)
# "91,1 và 65,7 nghìn tấn": the unit is written once, after the last number.
_UNIT_ONCE = re.compile(r"(?<![\d.,])(\d+(?:[.,]\d+)*)(?=(?:(?:,|\s+và)\s+\d+(?:[.,]\d+)*)+\s*"
                        r"(%|(?:(?:nghìn|triệu|tỷ|tỉ)\s+)?(?:tấn|USD|EUR|đồng)(?!\w)))", re.I)
_BETWEEN = re.compile(r"\s*(?:,|,?\s*và)\s*")                            # two amounts of one list
_LIST = re.compile(r",\s*(?:và\s+)?|\s+và\s+")
_VERB = re.compile(r"(?:(?:lần lượt|tương ứng|đạt|là|tăng|giảm|chiếm|ước|khoảng|với|ở|mức)\s*)+$", re.I)
_CAPITALS = re.compile(r"(?:[A-ZÀ-ỸĐ]\w*\s?)+$")


def clauses(text: str) -> list[str]:
    return [c for sentence in _END.split(_WRAPPED.sub(" ", text)) for c in _one_by_one(sentence)]


def _one_by_one(sentence: str) -> list[str]:
    """The sentence itself when it does not count in turn, or not clearly as many amounts as names."""
    if not _IN_TURN.search(sentence):
        return [sentence]
    sentence = _UNIT_ONCE.sub(r"\1 \2", sentence)
    lists = _lists_of_amounts(sentence)
    start = lists[0][0].start() if lists else 0
    verb = _VERB.search(sentence[:start])
    parts = _LIST.split(sentence[:verb.start()].strip()) if verb else []
    count = len(lists[0]) if lists else 0
    if count < 2 or len(parts) < count or any(len(amounts) != count for amounts in lists):
        return [sentence]
    before, names = _shared(parts, count)
    found, end = [], verb.start()
    for amounts in lists:
        how = _IN_TURN.sub(" ", sentence[end:amounts[0].start()]).strip(" ,")
        found += [f"{before}{name} {how} {amount[0]}" for name, amount in zip(names, amounts, strict=True)]
        end = amounts[-1].end()
    return found


def _lists_of_amounts(sentence: str) -> list[list[re.Match[str]]]:
    lists: list[list[re.Match[str]]] = []
    for amount in AMOUNT.finditer(sentence):
        if lists and _BETWEEN.fullmatch(sentence[lists[-1][-1].end():amount.start()]):
            lists[-1].append(amount)
        else:
            lists.append([amount])
    return lists


def _shared(parts: list[str], count: int) -> tuple[str, list[str]]:
    """What stands before all the names, and the names. "Xuất khẩu sang Nga", "Trung Quốc": only the capitals of the
    first are its name."""
    before, names = "".join(f"{p}, " for p in parts[:-count]), parts[-count:]
    capitals = _CAPITALS.search(names[0])
    if capitals and all(name[0].isupper() for name in names[1:]):
        before, names = before + names[0][:capitals.start()], [capitals[0], *names[1:]]
    return before, names
