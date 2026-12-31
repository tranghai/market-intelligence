"""What the search on the web needs from outside."""
from __future__ import annotations

from typing import Protocol

from mi.agents.evidence.domain.claims import Sentence


class WebWriter(Protocol):
    def write_from_web(self, question: str, pages: str, problems: list[str]) -> list[Sentence]:
        """The answer from the excerpts only; empty when they do not answer the question. Raises ModelUnavailable."""
        ...
