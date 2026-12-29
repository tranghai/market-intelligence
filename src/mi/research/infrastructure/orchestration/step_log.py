"""Which steps a question went through, how long each took and which tools it used."""
from __future__ import annotations

import time
from collections.abc import Callable
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

from mi.research.application.ports import GatewayTools
from mi.research.application.run_record import Step, ToolUse
from mi.research.infrastructure.time_limit import seconds_left

_current: ContextVar[Step | None] = ContextVar("current_step", default=None)


class StepLog:
    def __init__(self, on_step: Callable[[str], None] | None):
        """on_step: told the name of each step when it begins."""
        self.steps: list[Step] = []
        self._on_step = on_step

    def timed(self, step: Callable[[Any], dict[str, Any]]) -> Callable[[Any], dict[str, Any]]:
        """The step, written down, and not begun when the question has no time left."""
        def run(state: Any) -> dict[str, Any]:
            seconds_left(1)
            noted, started = Step(step.__name__, datetime.now(UTC)), time.monotonic()
            self.steps.append(noted)
            if self._on_step:
                self._on_step(step.__name__)
            before = _current.set(noted)
            try:
                return step(state)
            finally:
                _current.reset(before)
                noted.ms = round((time.monotonic() - started) * 1000)
        return run


class LoggedTools:
    """The gateway, with each call noted in the step that makes it."""

    def __init__(self, gateway: GatewayTools):
        self._gateway = gateway

    def call(self, tool: str, **args: Any) -> Any:
        started, error, result = time.monotonic(), None, None
        try:
            result = self._gateway.call(tool, **args)
            return result
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            if step := _current.get():
                ms = round((time.monotonic() - started) * 1000)
                step.tools.append(ToolUse(tool, args, ms, _evidence_ids(result), error, _passages(tool, result)))


def _evidence_ids(result: Any) -> tuple[str, ...]:
    """Of the passages, pages or single evidence row that came back; those of figures are in the claims."""
    rows = result if isinstance(result, list) else [result]
    return tuple(str(r["evidence_id"]) for r in rows if isinstance(r, dict) and r.get("evidence_id"))


def _passages(tool: str, result: Any) -> tuple[str, ...]:
    if tool != "search_documents" or not result:
        return ()
    return tuple(f"{h['title']}, {h['section']}\n{h['text']}" for h in result if h["text"])
