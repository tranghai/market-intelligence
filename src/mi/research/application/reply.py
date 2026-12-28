"""What the person who asked gets to see."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Reply:
    lines: list[str]
    notes: list[str]
    sources: list[str]
    rejected: list[str] = field(default_factory=list)      # sentences of the model that were not shown, and why


def joined(replies: list[Reply]) -> Reply:
    """One reply from those of the specialists, in their order."""
    return Reply([x for r in replies for x in r.lines], [x for r in replies for x in r.notes],
                 [x for r in replies for x in r.sources], [x for r in replies for x in r.rejected])
