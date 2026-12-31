"""The first reading of a question against the agents and industries a person expects."""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass

from mi.harness.application.agent import Handover
from mi.harness.application.ports import ModelUnavailable

Route = Mapping[str, frozenset[str]]             # agents, each with the labels it is given


@dataclass(frozen=True)
class CheckedRoute:
    question: str
    expected: Route
    got: Route | None                 # None: the model did not answer
    error: str = ""

    @property
    def is_right(self) -> bool:
        return self.got == self.expected


def check_routes(questions: Mapping[str, Route], read: Callable[[str], dict[str, Handover]]) -> Iterator[CheckedRoute]:
    """questions: each with what is expected of it. One after another, as they come."""
    for question, expected in questions.items():
        try:
            got = {agent: frozenset(given.labels) for agent, given in read(question).items()}
        except ModelUnavailable as exc:
            yield CheckedRoute(question, expected, None, str(exc))
        else:
            yield CheckedRoute(question, expected, got)
