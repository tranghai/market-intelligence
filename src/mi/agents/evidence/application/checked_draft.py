"""Sentences a model wrote about passages, kept only when their details are in the passages they name."""
from __future__ import annotations

from collections.abc import Callable

from mi.agents.evidence.domain.claims import Sentence
from mi.agents.evidence.domain.passages import (
    Passage,
    agreements_not_in,
    denials_not_in,
    describe_status,
    loosened_limits,
    not_written,
)

MAX_DRAFTS = 2

Write = Callable[[str, str, list[str]], list[Sentence]]      # question, passages, why the last draft was refused


def numbered(passages: list[Passage], shown: list[Passage] | None = None) -> str:
    """The passages as text for a model, each with its number in the whole list. shown: only these."""
    return "\n\n".join(f"[{n}] {_heading(p)}\n{p.text}" for n, p in enumerate(passages, 1)
                       if shown is None or p in shown)


def _heading(p: Passage) -> str:
    status = [describe_status(p) or "không rõ hiệu lực"] if p.doc_number else []
    return " | ".join([p.title, p.section, *status])


def evidence_of(draft: list[Sentence], passages: list[Passage]) -> dict[str, tuple[str, ...]]:
    return {s.text: tuple(passages[n - 1].evidence_id for n in s.claims) for s in draft}


def checked_draft(write: Write, question: str, passages: list[Passage],
                  given: str = "") -> tuple[list[Sentence], list[str]]:
    """The sentences that may be shown, and why others may not. In the last draft only the wrong ones are left out.
    given: text besides the passages whose details a sentence may repeat."""
    rejected: list[str] = []
    good: list[Sentence] = []
    for _ in range(MAX_DRAFTS):
        draft = write(question, numbered(passages), rejected)
        wrong = [(s, why) for s in draft if (why := _problem(s, given, passages))]
        good = [s for s in draft if s not in [w for w, _ in wrong]]
        if not wrong:
            break
        rejected += [f"Câu “{s.text}” {why}" for s, why in wrong]
    return good, rejected


def _problem(sentence: Sentence, given: str, passages: list[Passage]) -> str | None:
    if not sentence.claims or not all(1 <= n <= len(passages) for n in sentence.claims):
        return "không trỏ tới đúng số thứ tự của đoạn văn bản."
    cited = [passages[n - 1] for n in sentence.claims]
    absent = [*not_written(sentence.text, cited, given), *agreements_not_in(sentence.text, cited),
              *denials_not_in(sentence.text, cited), *loosened_limits(sentence.text, cited)]
    return f"có chi tiết không nằm trong đoạn nó trỏ tới: {', '.join(absent)}." if absent else None
