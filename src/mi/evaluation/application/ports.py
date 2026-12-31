"""What is evaluated."""
from __future__ import annotations

from datetime import date
from typing import Protocol

from mi.harness.application.reply import Reply
from mi.harness.application.run_record import Step


class Assistant(Protocol):
    """Answers one question."""

    @property
    def steps(self) -> list[Step]: ...

    def answer(self, question: str, today: date) -> Reply:
        """Raises ModelUnavailable."""
        ...

    def tokens(self) -> dict[str, tuple[int, int]]:
        """Read and written by each model."""
        ...
