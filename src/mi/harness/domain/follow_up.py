"""A question that leans on the ones before it, such as "còn sang Đức thì sao?"."""
from __future__ import annotations

import re
from dataclasses import dataclass

_NUMBER = re.compile(r"\d+(?:[.,/]\d+)*")


@dataclass(frozen=True)
class Turn:
    question: str                     # as it was understood
    answer: str


def is_faithful(restated: str, question: str, earlier: list[Turn]) -> bool:
    """Whether every number of the question is kept, and none is new to the conversation."""
    asked, now = set(_NUMBER.findall(question)), set(_NUMBER.findall(restated))
    said = {n for t in earlier for n in _NUMBER.findall(f"{t.question} {t.answer}")}
    return bool(restated.strip()) and asked <= now <= asked | said
