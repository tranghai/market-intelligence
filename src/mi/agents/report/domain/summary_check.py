"""Whether a sentence of a summary says only what the sections it names say."""
from __future__ import annotations

import re
from collections.abc import Mapping

from mi.agents.evidence.domain.claims import causes
from mi.agents.evidence.domain.passages import Passage, agreements_not_in, denials_not_in, loosened_limits, not_written

_CHANGE = re.compile(r"(tăng|giảm|cao hơn|thấp hơn)(?: khoảng)? (\d+(?:[.,]\d+)*)", re.I)
_UP = ("tăng", "cao hơn")
# Any number but those of a period: "năm 2026", "tháng 11", "11 tháng".
_AMOUNT = re.compile(r"(?<![\d.,/])(?<!năm )(?<!tháng )(?<!quý )\d+(?:[.,]\d+)*(?![\d/]|\s+tháng)", re.I)


def problems_in(sentence: str, sections: list[str]) -> list[str]:
    """What is wrong with the sentence; sections: the texts of those it names."""
    if not any(sections):
        return ["không dựa vào mục nào có nội dung"]
    passages = [Passage("", None, "", "", text) for text in sections]
    found = [("không có trong mục đã nêu", not_written(sentence, passages, "") + agreements_not_in(sentence, passages)),
             ("phủ định mà mục không viết", denials_not_in(sentence, passages)),
             ("sai giới hạn", loosened_limits(sentence, passages)),
             ("ngược chiều với mục", _turned_around(sentence, " ".join(sections))),
             ("nêu nguyên nhân", causes(sentence))]
    return [f"{what}: {', '.join(words)}" for what, words in found if words]


def dropped_caveats(sentence: str, caveats: Mapping[str, str]) -> str:
    """What has to be said with figures that the sentence repeats, and it does not say. caveats: by the line of a
    section that has the figures."""
    figures, said = set(_AMOUNT.findall(sentence)), sentence.lower()
    remarks = [remark for line, caveat in caveats.items() if figures & set(_AMOUNT.findall(line))
               for remark in re.split(r"(?<=\.)\s+", caveat)]
    return " ".join(r for r in dict.fromkeys(remarks) if r.rstrip(".").lower() not in said)


def _turned_around(sentence: str, written: str) -> list[str]:
    """Changes that the sections give in the other direction only: "tăng 6,4%" where they say "giảm 6,4%"."""
    known = {(_is_up(way), number) for way, number in _CHANGE.findall(written)}
    return [f"{way} {number}" for way, number in _CHANGE.findall(sentence)
            if (not _is_up(way), number) in known and (_is_up(way), number) not in known]


def _is_up(way: str) -> bool:
    return way.lower() in _UP
