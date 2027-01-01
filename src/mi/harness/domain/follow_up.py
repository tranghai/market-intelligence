"""A question that leans on what was said before: in this conversation ("còn sang Đức thì sao?"), or once and for all in
a note ("tôi làm xuất khẩu cà phê")."""
from __future__ import annotations

import re
from dataclasses import dataclass

_NUMBER = re.compile(r"\d+(?:[.,/]\d+)*")


@dataclass(frozen=True)
class Turn:
    question: str                     # as it was understood
    answer: str


@dataclass(frozen=True)
class Note:
    """What a person asked to be remembered about their work. It helps to read a question; it proves nothing."""
    id: str
    text: str


def is_faithful(restated: str, question: str, earlier: list[Turn], notes: list[Note]) -> bool:
    """Whether every number of the question is kept, and none is new to the conversation and the notes."""
    asked, now = set(_NUMBER.findall(question)), set(_NUMBER.findall(restated))
    said = {n for t in earlier for n in _NUMBER.findall(f"{t.question} {t.answer}")}
    said |= {n for note in notes for n in _NUMBER.findall(note.text)}
    return bool(restated.strip()) and asked <= now <= asked | said
