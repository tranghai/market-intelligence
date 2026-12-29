"""What a question about trade asks for, once its words are codes, and which plans of a model are accepted."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

ALL_GOODS = ("TOTAL", "Tất cả hàng hóa")
WORLD = ("WLD", "Thế giới")
MAX_QUESTIONS = 3                     # each costs up to four tool calls


class PlanRejected(ValueError):
    """The plan does not follow from the question; the message is for the person who asked."""


class NotLoaded(PlanRejected):
    """The question is clear, but asks for figures the data does not have."""


@dataclass(frozen=True)
class TradeQuestion:
    commodity: str                    # code and name of the group, as find_codes gives them
    commodity_name: str
    partner: str
    partner_name: str
    flow: str                         # X exports, M imports
    year: int
    against: int | None = None        # the year to compare with
    months: int | None = None         # the first months of the year; None: as many as there are figures for


@dataclass(frozen=True)
class TradePlan:
    """What a model read in a question. Nothing in it is trusted before trade_questions."""
    flow: str
    commodities: tuple[str, ...]
    partners: tuple[str, ...]
    year: int
    against: int | None
    months: int | None


def trade_questions(plan: TradePlan, commodities: Mapping[str, str], partners: Mapping[str, str],
                    this_year: int) -> list[TradeQuestion]:
    """One question for each commodity and market of the plan. commodities and partners: code to name of what the plan
    may choose from. A plan with any other code, or without any of the countries offered, is refused."""
    named = set(partners) - {WORLD[0]}
    if not plan.commodities or not set(plan.commodities) <= set(commodities):
        raise PlanRejected("Không xác định được mặt hàng trong câu hỏi.")
    if not set(plan.partners) <= set(partners) or not set(plan.partners) & (named or {WORLD[0]}):
        raise PlanRejected("Không xác định được thị trường trong câu hỏi.")
    if not 2000 <= plan.year <= this_year or not 1 <= (plan.months or 1) <= 12:
        raise PlanRejected("Không xác định được kỳ số liệu trong câu hỏi.")
    if plan.against is not None and not 2000 <= plan.against < plan.year:
        raise PlanRejected("Không xác định được năm để so sánh trong câu hỏi.")
    pairs = [(c, p) for c in dict.fromkeys(plan.commodities) for p in dict.fromkeys(plan.partners)]
    if len(pairs) > MAX_QUESTIONS:
        raise PlanRejected(f"Mỗi lần chỉ trả lời được tối đa {MAX_QUESTIONS} cặp mặt hàng và thị trường.")
    months = None if plan.months == 12 else plan.months      # a year that is not over: its latest months, and a note
    return [TradeQuestion(c, commodities[c], p, partners[p], plan.flow, plan.year, plan.against, months)
            for c, p in pairs]
