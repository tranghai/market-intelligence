"""Whether a sentence of a summary says only what the sections it names say."""
from __future__ import annotations

import re

from mi.agents.evidence.domain.claims import causes
from mi.agents.evidence.domain.passages import Passage, agreements_not_in, denials_not_in, loosened_limits, not_written

_CHANGE = re.compile(r"(tăng|giảm|cao hơn|thấp hơn)(?: khoảng)? (\d+(?:[.,]\d+)*)", re.I)
_UP = ("tăng", "cao hơn")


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


def _turned_around(sentence: str, written: str) -> list[str]:
    """Changes that the sections give in the other direction only: "tăng 6,4%" where they say "giảm 6,4%"."""
    known = {(_is_up(way), number) for way, number in _CHANGE.findall(written)}
    return [f"{way} {number}" for way, number in _CHANGE.findall(sentence)
            if (not _is_up(way), number) in known and (_is_up(way), number) not in known]


def _is_up(way: str) -> bool:
    return way.lower() in _UP
