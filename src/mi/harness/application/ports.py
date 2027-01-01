"""What the harness needs from outside, and the errors it understands."""
from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from typing import Any, Protocol

from mi.harness.application.agent import Handover
from mi.harness.application.brief import Brief, Outline, Section, SummaryPoint
from mi.harness.application.run_record import FinishedRun, PastRun
from mi.harness.domain.follow_up import Note, Turn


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

    def restate(self, question: str, earlier: list[Turn], notes: list[Note]) -> str:
        """The question so that it can be read without the turns before it and the notes of the person."""
        ...

    def route(self, question: str, today: date) -> dict[str, Handover]:
        """The agents the question needs. None: out of scope."""
        ...


class Editor(Protocol):
    """Plans a brief and sums it up. Both methods raise ModelUnavailable."""

    def outline(self, topic: str, today: date) -> Outline:
        """Raises TopicRefused when the loaded data answers no question on the topic."""
        ...

    def summary(self, topic: str, sections: Sequence[Section]) -> tuple[SummaryPoint, ...]:
        """Empty when nothing was written that the sections prove."""
        ...


class RunStore(Protocol):
    """The runs of one person."""

    def save(self, run: FinishedRun) -> None: ...

    def save_brief(self, brief: Brief) -> None: ...

    def latest(self, limit: int) -> list[PastRun]:
        """The newest first."""
        ...

    def turns(self, conversation: str) -> list[Turn]:
        """The questions of a conversation that got an answer, in order."""
        ...


class Memory(Protocol):
    """What one person asked to be remembered, from one conversation to the next."""

    def notes(self) -> list[Note]: ...

    def add(self, text: str) -> None: ...

    def forget(self, note: Note) -> None: ...
