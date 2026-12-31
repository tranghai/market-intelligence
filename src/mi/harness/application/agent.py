"""The contract of an agent: what it is given, and the steps it goes through. The harness runs any such agent."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any


@dataclass(frozen=True)
class Task:
    question: str                     # the whole question
    part: str                         # what this agent answers of it; the question itself when it was not split
    today: date


@dataclass(frozen=True)
class Agent:
    """Each step gets the task and what the step before it returned (None for the first). A Reply ends the agent;
    anything else goes to the next step. A step is shown and kept under the name of its function."""
    steps: tuple[Callable[[Task, Any], Any], ...]
    part_of: Callable[[str, str], str]     # question, the part a model proposes: the part to use, as checked by code
    again: str | None = None               # the step that follows the last one when that gives no Reply
