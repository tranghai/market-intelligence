"""What planning and summing up need from a model."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Protocol

from mi.harness.application.brief import Outline, Section, SummaryPoint


class BriefModel(Protocol):
    """Every method raises ModelUnavailable."""

    def outline(self, topic: str, today: date, coverage: Sequence[str], problems: Sequence[str]) -> Outline:
        """coverage: what the loaded data holds and until when. problems: why questions of the draft before cannot be
        answered. No parts when the data answers nothing on the topic."""
        ...

    def summary(self, topic: str, sections: Sequence[Section], problems: Sequence[str]) -> list[SummaryPoint]:
        """problems: why the draft before was refused."""
        ...
