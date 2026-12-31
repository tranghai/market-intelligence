"""FiguresModel on a chat model."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Literal

from pydantic import BaseModel, create_model

from mi.agents.evidence.domain.claims import Sentence
from mi.agents.figures.domain.trade_question import Order, Owner, TradePlan
from mi.agents.figures.infrastructure.prompts import PLAN, WRITE
from mi.harness.infrastructure.llm.model_chain import ModelChain
from mi.harness.infrastructure.llm.structured_chat import ask, tag


class PlanReply(BaseModel):
    supported: bool
    flow: Literal["X", "M"]
    year: int
    months: int | None
    month: int | None
    against: int | None
    against_whole_year: bool
    rank: Literal["none", "markets", "goods"]
    order: Order
    top: int | None
    among: int | None
    owners: list[Owner]
    share: bool


class SentenceReply(BaseModel):
    text: str
    claims: list[int]


class AnswerReply(BaseModel):
    sentences: list[SentenceReply]


class LangChainFiguresModel:
    """careful reads the question into a plan; quick writes, which needs no reasoning."""

    def __init__(self, careful: ModelChain, quick: ModelChain):
        self._careful, self._quick = careful, quick

    def plan_trade(self, question: str, commodities: Mapping[str, str], partners: Mapping[str, str],
                   today: date) -> TradePlan | None:
        offered = "\n".join(tag(name, "\n".join(f"{code}: {text}" for code, text in codes.items()))
                            for name, codes in (("commodities", commodities), ("partners", partners)))
        # The schema itself lists the codes, so the server cannot return another one.
        schema = create_model("PlanReply", __base__=PlanReply, commodities=(list[Literal[tuple(commodities)]], ...),
                              partners=(list[Literal[tuple(partners)]], ...))
        plan = ask(self._careful, schema, PLAN, f"Hôm nay: {today}\n{offered}\n{tag('question', question)}")
        if not plan.supported:
            return None
        return TradePlan(plan.flow, tuple(plan.commodities), tuple(plan.partners), plan.year, plan.against, plan.months,
                         plan.month, plan.against_whole_year, tuple(plan.owners), plan.share, plan.rank, plan.order,
                         plan.top, plan.among)

    def write(self, question: str, claims: list[str], problems: list[str]) -> list[Sentence]:
        numbered = "\n".join(f"{n}. {claim}" for n, claim in enumerate(claims, 1))
        parts = [tag("question", question), tag("claims", numbered)]
        if problems:
            parts.append(tag("problems", "\n".join(problems)))
        reply = ask(self._quick, AnswerReply, WRITE, "\n".join(parts))
        return [Sentence(s.text, tuple(s.claims)) for s in reply.sentences]
