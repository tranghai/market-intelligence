"""What the harness needs from outside, and the errors it understands."""
from __future__ import annotations

from datetime import date
from typing import Any, Protocol

from mi.harness.application.agent import Handover
from mi.harness.application.run_record import FinishedRun, PastRun
from mi.harness.domain.follow_up import Turn


class GatewayTools(Protocol):
    def call(self, tool: str, **args: Any) -> Any:
        """Run one tool of the Retrieval Gateway; the arguments and results are described in its MCP server."""
        ...


class ModelUnavailable(RuntimeError):
    """The model did not answer, or not in the form asked for."""


class OutOfTime(ModelUnavailable):
    """The time for one question is over."""


class GatewayUnavailable(ModelUnavailable):
    """The gateway does not answer, so neither does the agent; what others have ready is still shown."""


class ToolFailed(RuntimeError):
    """The gateway answered that it could not run the tool, and why."""


class QuestionReader(Protocol):
    """Reads a question before any agent does. Every method raises ModelUnavailable."""
    out_of_scope: str                 # what the asker is told when no agent fits

    def restate(self, question: str, earlier: list[Turn]) -> str:
        """The question so that it can be read without the turns before it."""
        ...

    def route(self, question: str, today: date) -> dict[str, Handover]:
        """The agents the question needs. None: out of scope."""
        ...


class RunStore(Protocol):
    """The runs of one person."""

    def save(self, run: FinishedRun) -> None: ...

    def latest(self, limit: int) -> list[PastRun]:
        """The newest first."""
        ...
