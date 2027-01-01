"""The editor of a brief: plans questions that the loaded data can answer, and keeps of a summary only the
sentences that the sections prove, each with the remarks its figures need."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import replace
from datetime import date
from typing import Any

from mi.agents.report.application.ports import BriefModel
from mi.agents.report.domain.outline_check import cannot_be_answered
from mi.agents.report.domain.summary_check import dropped_caveats, problems_in
from mi.harness.application.brief import Outline, Section, SubQuestion, SummaryPoint, TopicRefused
from mi.harness.application.ports import GatewayTools

MOST_PARTS = 6
DRAFTS = 2


class BriefEditor:
    def __init__(self, tools: GatewayTools, model: BriefModel, most_pairs: int):
        """most_pairs: of goods and markets that one question about trade may name."""
        self._tools, self._model, self._most_pairs = tools, model, most_pairs

    def outline(self, topic: str, today: date) -> Outline:
        """The better of two drafts, without the questions that cannot be answered. When that is all of them they stay:
        each section then says what is missing. Raises TopicRefused, and ModelUnavailable."""
        datasets = self._tools.call("list_datasets")
        coverage = [line for d in datasets if (line := _covers(d))]
        until = max((date.fromisoformat(d["trade_to"]) for d in datasets if d["trade_to"]), default=None)
        drafts: list[tuple[list[SubQuestion], Outline]] = []
        problems: list[str] = []
        for _ in range(DRAFTS):
            proposed = self._model.outline(topic, today, coverage, problems)
            parts = list({p.question: p for p in proposed.parts if p.question.strip()}.values())[:MOST_PARTS]
            if not parts:
                break
            wrong = {p: why for p in parts if (why := self._why_not(p.question, until))}
            drafts.append(([p for p in parts if p not in wrong], replace(proposed, parts=tuple(parts))))
            if not wrong:
                break
            problems = [f"“{p.question}”: {'; '.join(why)}" for p, why in wrong.items()]
        if not drafts:
            raise TopicRefused(f"dữ liệu đã nạp không có phần nào về “{topic}”")
        good, outline = max(drafts, key=lambda draft: len(draft[0]))
        return replace(outline, parts=tuple(good)) if good else outline

    def _why_not(self, question: str, until: date | None) -> list[str]:
        named = self._tools.call("find_codes", text=question)
        goods, markets = ([c["matched"] for c in named[kind]] for kind in ("commodities", "partners"))
        return cannot_be_answered(question, goods, markets, until, self._most_pairs)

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
        return tuple(replace(p, caveat=_caveat(p, sections)) for p in kept)


def _checked(points: list[SummaryPoint], sections: Sequence[Section]) -> tuple[list[SummaryPoint], list[str]]:
    good, problems = [], []
    for point in points:
        wrong = problems_in(point.text, [sections[n - 1].text for n in point.sections if 1 <= n <= len(sections)])
        if wrong:
            problems.append(f"“{point.text}”: {'; '.join(wrong)}")
        else:
            good.append(point)
    return good, problems


def _caveat(point: SummaryPoint, sections: Sequence[Section]) -> str:
    """What the sections it names say about its figures and it leaves out."""
    named = [sections[n - 1].caveats for n in point.sections if 1 <= n <= len(sections)]
    return dropped_caveats(point.text, {line: caveat for caveats in named for line, caveat in caveats.items()})


def _covers(dataset: dict[str, Any]) -> str | None:
    """One line on a dataset that has something to read."""
    until = dataset["trade_to"] or dataset["indicator_to"]
    if until is None and not dataset["documents"]:
        return None
    return f"{dataset['name']} ({dataset['publisher']}): " + (f"số liệu đến {until}" if until else "văn bản")
