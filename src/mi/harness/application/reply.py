"""What the person who asked gets to see."""
from __future__ import annotations

from dataclasses import dataclass, field

FROM_WEB = "Từ web, chưa kiểm duyệt, không dùng để tính toán"


@dataclass(frozen=True)
class Reply:
    lines: list[str]
    notes: list[str]
    sources: list[str]
    rejected: list[str] = field(default_factory=list)      # sentences of the model that were not shown, and why
    from_web: list[str] = field(default_factory=list)      # unreviewed; shown apart from lines
    not_loaded: bool = False                               # in scope, but the loaded data has no answer
    evidence: dict[str, tuple[str, ...]] = field(default_factory=dict)     # a sentence shown: evidence ids behind it
    caveats: dict[str, str] = field(default_factory=dict)  # a sentence shown: what to say with its figures elsewhere
    partial: bool = False                                  # something asked has no answer; the notes say what
    understood: str | None = None                          # a follow-up question, as it was read
    labels: tuple[str, ...] = ()                           # what the question was taken to be about


def as_text(lines: list[str]) -> str:
    """Sentences one after the other; items of a list, which begin with a dash, each on its own line."""
    text = ""
    for before, line in zip(["", *lines], lines, strict=False):
        in_list = line.startswith("- ") or before.startswith("- ")
        text += ("\n" if in_list else " " if before else "") + line
    return text


def shown(reply: Reply) -> str:
    """The whole answer as text: sentences, what comes from the web, notes and sources."""
    parts = [as_text(reply.lines)] if reply.lines else []
    if reply.from_web:
        parts.append(f"{FROM_WEB}:\n{as_text(reply.from_web)}")
    parts += [bullets(title, lines) for title, lines in (("Lưu ý", reply.notes), ("Nguồn", reply.sources)) if lines]
    return "\n\n".join(parts)


def bullets(title: str, lines: list[str]) -> str:
    return "\n".join([f"{title}:", *(f"- {line}" for line in lines)])


def joined(replies: list[Reply]) -> Reply:
    """One reply from those of the agents, in their order."""
    return Reply([x for r in replies for x in r.lines], [x for r in replies for x in r.notes],
                 [x for r in replies for x in r.sources], [x for r in replies for x in r.rejected],
                 [x for r in replies for x in r.from_web], any(r.not_loaded for r in replies),
                 {line: ids for r in replies for line, ids in r.evidence.items()},
                 {line: caveat for r in replies for line, caveat in r.caveats.items()},
                 any(r.partial or not r.lines for r in replies),
                 next((r.understood for r in replies if r.understood), None))
