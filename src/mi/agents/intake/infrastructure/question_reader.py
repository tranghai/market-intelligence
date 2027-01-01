"""QuestionReader on a chat model."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Literal

from pydantic import BaseModel, create_model

from mi.agents.intake.infrastructure.prompts import OUT_OF_SCOPE, RESTATE, ROUTE
from mi.harness.application.agent import Handover
from mi.harness.domain.follow_up import Note, Turn
from mi.harness.domain.manifest import Label
from mi.harness.infrastructure.llm.model_chain import ModelChain
from mi.harness.infrastructure.llm.structured_chat import ask, tag

AGENTS = {"numbers": ["figures"], "documents": ["origin_rules"], "out_of_scope": [],
          "numbers_and_documents": ["figures", "origin_rules"]}


class QuestionReply(BaseModel):
    question: str


class RouteReply(BaseModel):
    route: Literal["numbers", "documents", "numbers_and_documents", "out_of_scope"]
    about_figures: str
    about_texts: str


class LangChainQuestionReader:
    def __init__(self, models: ModelChain, sectors: Mapping[str, Label]):
        """sectors: the industries the agent for figures covers."""
        self._models = models
        self.out_of_scope = OUT_OF_SCOPE.format(sectors=", ".join(s.name.lower() for s in sectors.values()))
        listed = "\n".join(f"{code} ({s.name}): {s.covers}." for code, s in sectors.items())
        self._route = f"{ROUTE}\n{tag('sectors', listed)}"
        # The schema itself lists the codes, so the server cannot return another one.
        sector = create_model("SectorReply", code=(Literal[tuple(sectors)], ...), question=(str, ...))
        self._reply = create_model("RouteReply", __base__=RouteReply, sectors=(list[sector], ...))

    def restate(self, question: str, earlier: list[Turn], notes: list[Note]) -> str:
        known = tag("notes", "\n".join(f"- {note.text}" for note in notes)) + "\n" if notes else ""
        said = "\n".join(tag("turn", f"Hỏi: {t.question}\nĐáp: {t.answer}") for t in earlier)
        return ask(self._models, QuestionReply, RESTATE, f"{known}{said}\n{tag('question', question)}").question

    def route(self, question: str, today: date) -> dict[str, Handover]:
        reply = ask(self._models, self._reply, self._route, f"Hôm nay: {today}\n{tag('question', question)}")
        handovers = {"figures": Handover(reply.about_figures, {s.code: s.question for s in reply.sectors}),
                     "origin_rules": Handover(reply.about_texts)}
        return {agent: handovers[agent] for agent in AGENTS[reply.route]}
