"""BriefModel on a chat model."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date

from pydantic import BaseModel

from mi.agents.report.infrastructure.prompts import OUTLINE, SUMMARY
from mi.harness.application.brief import Outline, Section, SubQuestion, SummaryPoint
from mi.harness.domain.manifest import Label
from mi.harness.infrastructure.llm.model_chain import ModelChain
from mi.harness.infrastructure.llm.structured_chat import ask, tag


class PartReply(BaseModel):
    heading: str
    question: str


class OutlineReply(BaseModel):
    title: str
    parts: list[PartReply]


class PointReply(BaseModel):
    text: str
    sections: list[int]


class SummaryReply(BaseModel):
    points: list[PointReply]


class LangChainBriefModel:
    def __init__(self, models: ModelChain, sectors: Mapping[str, Label], most_pairs: int):
        """sectors: the industries that questions can be about. most_pairs: of goods and markets in one question."""
        self._models = models
        self._outline = OUTLINE.format(sectors="\n".join(f"  - {s.name}: {s.covers}." for s in sectors.values()),
                                       most=most_pairs)

    def outline(self, topic: str, today: date, coverage: Sequence[str], problems: Sequence[str]) -> Outline:
        parts = [f"Hôm nay: {today}", tag("coverage", "\n".join(coverage)), tag("topic", topic)]
        if problems:
            parts.append(tag("problems", "\n".join(problems)))
        reply = ask(self._models, OutlineReply, self._outline, "\n".join(parts))
        return Outline(reply.title, tuple(SubQuestion(p.heading, p.question) for p in reply.parts))

    def summary(self, topic: str, sections: Sequence[Section], problems: Sequence[str]) -> list[SummaryPoint]:
        listed = "\n\n".join(f"{n}. {s.heading}\n{s.text or 'Không có nội dung.'}" for n, s in enumerate(sections, 1))
        parts = [tag("topic", topic), tag("sections", listed)]
        if problems:
            parts.append(tag("problems", "\n".join(problems)))
        reply = ask(self._models, SummaryReply, SUMMARY, "\n".join(parts))
        return [SummaryPoint(p.text.replace("**", ""), tuple(p.sections)) for p in reply.points]
