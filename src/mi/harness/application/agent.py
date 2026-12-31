"""The contract of an agent: what it is given, and the steps it goes through. The harness runs any such agent."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any


@dataclass(frozen=True)
class Handover:
    """What the first reading of a question gives an agent."""
    part: str = ""                    # what the agent should answer of it, to be read alone; empty: not split
    # What it is about, from the labels in the manifest of the agent, each with the question about that alone; empty
    # when there is only one.
    labels: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class Task:
    question: str                     # the whole question
    part: str                         # what this agent answers of it; the question itself when it was not split
    today: date
    labels: Mapping[str, str] = field(default_factory=dict)      # as in Handover


@dataclass(frozen=True)
class Agent:
    """Each step gets the task and what the step before it returned (None for the first). A Reply ends the agent;
    anything else goes to the next step. A step is shown and kept under the name of its function."""
    steps: tuple[Callable[[Task, Any], Any], ...]
    part_of: Callable[[str, str], str]     # question, the part a model proposes: the part to use, as checked by code
    again: str | None = None               # the step that follows the last one when that gives no Reply
