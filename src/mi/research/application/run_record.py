"""What one question leaves behind: its steps, tool calls, answer and evidence, to be kept and looked up later."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from mi.research.application.reply import Reply


@dataclass(frozen=True)
class ToolUse:
    tool: str
    arguments: dict[str, Any]
    ms: int
    evidence_ids: tuple[str, ...]
    error: str | None = None
    passages: tuple[str, ...] = ()    # of legal texts that were read; for grading, not kept in the database


@dataclass
class Step:
    name: str
    started_at: datetime
    ms: int = 0
    tools: list[ToolUse] = field(default_factory=list)


@dataclass(frozen=True)
class FinishedRun:
    conversation: str
    question: str                     # as typed; reply.understood is what it was taken for
    reply: Reply | None               # None: stopped, for the reason in stopped
    stopped: str | None
    steps: list[Step]
    tokens: dict[str, tuple[int, int]]          # read and written by each model
    started_at: datetime
    finished_at: datetime


@dataclass(frozen=True)
class PastRun:
    question: str
    asked_at: datetime
    seconds: float
    answer: str                       # as it was shown
