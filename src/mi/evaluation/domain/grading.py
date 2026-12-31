"""Grading an answer against signs of the expected one: numbers and names it must have, and must not have."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

# refused: the answer says that the data is missing although an answer was expected; honest, but no answer.
Outcome = Literal["pass", "wrong", "refused", "failed"]


@dataclass(frozen=True)
class Expected:
    must: tuple[str, ...] = ()        # regular expressions
    must_not: tuple[str, ...] = ()
    refuses: bool = False             # the right answer is that the data is missing


@dataclass(frozen=True)
class Grade:
    outcome: Outcome
    missing: tuple[str, ...] = ()
    unwanted: tuple[str, ...] = ()


def grade(text: str, expected: Expected, *, answered: bool) -> Grade:
    """answered: whether the answer has any statement, or only says what is missing."""
    missing = tuple(p for p in expected.must if not re.search(p, text, re.I))
    unwanted = tuple(m[0] for p in expected.must_not if (m := re.search(p, text, re.I)))
    if unwanted or (expected.refuses and answered):
        return Grade("wrong", missing, unwanted)
    if not missing:
        return Grade("pass")
    return Grade("wrong" if answered else "refused", missing)
