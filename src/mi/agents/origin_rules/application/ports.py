"""What the steps need from outside."""
from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Protocol

from mi.agents.evidence.domain.claims import Draft


class DocumentSpecialist(Protocol):
    """Every method raises ModelUnavailable."""

    def search_more(self, question: str, today: date, found: str, search: Callable[..., str], *,
                    not_enough: bool = False) -> None:
        """Call search(query, agreement, as_of) until the passages are enough, or not at all when found is.
        not_enough: the passages found did not answer the question."""
        ...

    def write(self, question: str, passages: str, problems: list[str]) -> Draft:
        """The answer from the passages only; no sentences when they do not answer the question."""
        ...
