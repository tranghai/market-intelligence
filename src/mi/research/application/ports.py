"""What the steps need from outside."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any, Literal, Protocol

from mi.research.domain.claims import Sentence
from mi.research.domain.trade_question import TradePlan

Route = Literal["numbers", "documents", "both", "out_of_scope"]


class GatewayTools(Protocol):
    def call(self, tool: str, **args: Any) -> Any:
        """Run one tool of the Retrieval Gateway; the arguments and results are described in its MCP server."""
        ...


class ModelUnavailable(RuntimeError):
    """The model did not answer, or not in the form asked for."""


class QuestionModel(Protocol):
    """Every method raises ModelUnavailable."""

    def route(self, question: str, today: date) -> Route:
        """Which specialists the question needs."""
        ...

    def plan_trade(self, question: str, commodities: Mapping[str, str], partners: Mapping[str, str],
                   today: date) -> TradePlan | None:
        """What to read, chosen from the codes given. None: the question needs other figures or another calculation."""
        ...

    def write(self, question: str, claims: list[str], problems: list[str]) -> list[Sentence]:
        """The answer in a few sentences, from the claims only. problems: why the last draft was refused."""
        ...
