"""The editor of a brief: plans the questions from what the loaded data covers, and keeps of a summary only the
sentences that the sections prove."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from typing import Any

from mi.agents.report.application.ports import BriefModel
from mi.agents.report.domain.summary_check import problems_in
from mi.harness.application.brief import Outline, Section, SummaryPoint, TopicRefused
from mi.harness.application.ports import GatewayTools

MOST_PARTS = 6
DRAFTS = 2


class BriefEditor:
    def __init__(self, tools: GatewayTools, model: BriefModel):
        self._tools, self._model = tools, model

    def outline(self, topic: str, today: date) -> Outline:
        """Raises TopicRefused, and ModelUnavailable."""
        coverage = [line for d in self._tools.call("list_datasets") if (line := _covers(d))]
        proposed = self._model.outline(topic, today, coverage)
        parts = tuple({p.question: p for p in proposed.parts if p.question.strip()}.values())[:MOST_PARTS]
        if not parts:
            raise TopicRefused(f"dữ liệu đã nạp không có phần nào về “{topic}”")
        return replace(proposed, parts=parts)

    def summary(self, topic: str, sections: Sequence[Section]) -> tuple[SummaryPoint, ...]:
        """The best of two drafts: the second is asked for only when something in the first was refused."""
        if not any(s.text for s in sections):
            return ()
        kept: list[SummaryPoint] = []
        problems: list[str] = []
        for _ in range(DRAFTS):
            good, problems = _checked(self._model.summary(topic, sections, problems), sections)
            kept = max(kept, good, key=len)
            if not problems:
                break
        return tuple(kept)


def _checked(points: list[SummaryPoint], sections: Sequence[Section]) -> tuple[list[SummaryPoint], list[str]]:
    good, problems = [], []
    for point in points:
        wrong = problems_in(point.text, [sections[n - 1].text for n in point.sections if 1 <= n <= len(sections)])
        if wrong:
            problems.append(f"“{point.text}”: {'; '.join(wrong)}")
        else:
            good.append(point)
    return good, problems


def _covers(dataset: dict[str, Any]) -> str | None:
    """One line on a dataset that has something to read."""
    until = dataset["trade_to"] or dataset["indicator_to"]
    if until is None and not dataset["documents"]:
        return None
    return f"{dataset['name']} ({dataset['publisher']}): " + (f"số liệu đến {until}" if until else "văn bản")
