"""What the person who asked gets to see."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Reply:
    lines: list[str]
    notes: list[str]
    sources: list[str]
    rejected: list[str] = field(default_factory=list)      # sentences of the model that were not shown, and why
    from_web: list[str] = field(default_factory=list)      # unreviewed; shown apart from lines
    not_loaded: bool = False                               # in scope, but the loaded data has no answer


def as_text(lines: list[str]) -> str:
    """Sentences one after the other; items of a list, which begin with a dash, each on its own line."""
    text = ""
    for before, line in zip(["", *lines], lines, strict=False):
        in_list = line.startswith("- ") or before.startswith("- ")
        text += ("\n" if in_list else " " if before else "") + line
    return text


def joined(replies: list[Reply]) -> Reply:
    """One reply from those of the specialists, in their order."""
    return Reply([x for r in replies for x in r.lines], [x for r in replies for x in r.notes],
                 [x for r in replies for x in r.sources], [x for r in replies for x in r.rejected],
                 [x for r in replies for x in r.from_web], any(r.not_loaded for r in replies))
