"""What the harness needs from outside, and the errors it understands."""
from __future__ import annotations

from typing import Any, Protocol

from mi.harness.application.run_record import FinishedRun, PastRun


class GatewayTools(Protocol):
    def call(self, tool: str, **args: Any) -> Any:
        """Run one tool of the Retrieval Gateway; the arguments and results are described in its MCP server."""
        ...


class ModelUnavailable(RuntimeError):
    """The model did not answer, or not in the form asked for."""


class OutOfTime(ModelUnavailable):
    """The time for one question is over."""


class RunStore(Protocol):
    """The runs of one person."""

    def save(self, run: FinishedRun) -> None: ...

    def latest(self, limit: int) -> list[PastRun]:
        """The newest first."""
        ...
