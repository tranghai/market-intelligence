"""What the steps need from outside."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Protocol

from mi.agents.evidence.domain.claims import Sentence
from mi.agents.figures.domain.sector_question import Indicator, SectorPlan
from mi.agents.figures.domain.trade_question import TradePlan


class FiguresModel(Protocol):
    """Every method raises ModelUnavailable."""

    def plan_trade(self, question: str, commodities: Mapping[str, str], partners: Mapping[str, str],
                   today: date) -> TradePlan | None:
        """What to read, chosen from the codes given. None: the question needs other figures or another calculation."""
        ...

    def plan_sectors(self, question: str, indicators: Mapping[str, Indicator], today: date) -> SectorPlan | None:
        """As plan_trade, for the industries that are not foreign trade."""
        ...

    def write(self, question: str, claims: list[str], problems: list[str]) -> list[Sentence]:
        """The answer in a few sentences, from the claims only. problems: why the last draft was refused."""
        ...
