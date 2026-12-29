"""What the steps need from outside."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal, Protocol

from mi.research.application.reply import Reply
from mi.research.application.run_record import FinishedRun, PastRun, Step
from mi.research.domain.claims import Sentence
from mi.research.domain.follow_up import Turn
from mi.research.domain.trade_question import TradePlan

Route = Literal["numbers", "documents", "both", "out_of_scope"]


@dataclass(frozen=True)
class Routing:
    route: Route
    about_figures: str                # for "both": each part of the question, to be read alone
    about_texts: str


class GatewayTools(Protocol):
    def call(self, tool: str, **args: Any) -> Any:
        """Run one tool of the Retrieval Gateway; the arguments and results are described in its MCP server."""
        ...


class ModelUnavailable(RuntimeError):
    """The model did not answer, or not in the form asked for."""


class OutOfTime(ModelUnavailable):
    """The time for one question is over."""


class Agent(Protocol):
    """Answers one question."""

    @property
    def steps(self) -> list[Step]: ...

    def answer(self, question: str, today: date) -> Reply:
        """Raises ModelUnavailable."""
        ...

    def tokens(self) -> dict[str, tuple[int, int]]:
        """Read and written by each model."""
        ...


class QuestionModel(Protocol):
    """Every method raises ModelUnavailable."""

    def restate(self, question: str, earlier: list[Turn]) -> str:
        """The question so that it can be read without the turns before it."""
        ...

    def route(self, question: str, today: date) -> Routing:
        """Which specialists the question needs."""
        ...

    def plan_trade(self, question: str, commodities: Mapping[str, str], partners: Mapping[str, str],
                   today: date) -> TradePlan | None:
        """What to read, chosen from the codes given. None: the question needs other figures or another calculation."""
        ...

    def write(self, question: str, claims: list[str], problems: list[str]) -> list[Sentence]:
        """The answer in a few sentences, from the claims only. problems: why the last draft was refused."""
        ...


class DocumentSpecialist(Protocol):
    """Every method raises ModelUnavailable."""

    def search_more(self, question: str, today: date, found: str, search: Callable[..., str], *,
                    not_enough: bool = False) -> None:
        """Call search(query, agreement, as_of) until the passages are enough, or not at all when found is.
        not_enough: the passages found did not answer the question."""
        ...

    def write(self, question: str, passages: str, problems: list[str]) -> list[Sentence]:
        """The answer from the passages only; empty when they do not answer the question."""
        ...


class WebWriter(Protocol):
    def write_from_web(self, question: str, pages: str, problems: list[str]) -> list[Sentence]:
        """The answer from the excerpts only; empty when they do not answer the question. Raises ModelUnavailable."""
        ...


class RunStore(Protocol):
    """The runs of one person."""

    def save(self, run: FinishedRun) -> None: ...

    def latest(self, limit: int) -> list[PastRun]:
        """The newest first."""
        ...
