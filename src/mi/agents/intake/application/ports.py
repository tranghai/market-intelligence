"""What the first reading of a question gives."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from typing import Literal, Protocol

from mi.harness.domain.follow_up import Turn

Route = Literal["numbers", "documents", "both", "out_of_scope"]


@dataclass(frozen=True)
class Routing:
    route: Route
    about_figures: str                # for "both": each part of the question, to be read alone
    about_texts: str


class QuestionReader(Protocol):
    """Every method raises ModelUnavailable."""

    def restate(self, question: str, earlier: list[Turn]) -> str:
        """The question so that it can be read without the turns before it."""
        ...

    def route(self, question: str, today: date) -> Routing:
        """Which specialists the question needs."""
        ...
