"""Sentences a model wrote about passages, kept only when their details are in the passages they name."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from mi.agents.evidence.domain.claims import Draft, Sentence, says_what_is_missing
from mi.agents.evidence.domain.passages import (
    Passage,
    agreements_not_in,
    denials_not_in,
    describe_status,
    loosened_limits,
    not_written,
)
from mi.agents.evidence.domain.tariff_shift import shifts_not_in

MAX_DRAFTS = 2

Write = Callable[[str, str, list[str]], Draft]     # question, passages, why the last draft was refused
Check = Callable[[str, list[Passage]], list[str]]  # a sentence and its passages: what in it they do not prove


@dataclass(frozen=True)
class Checked:
    sentences: list[Sentence]         # that may be shown
    rejected: list[str]               # the others, and why
    missing: str | None               # what of the question they leave unanswered, for the reader; None: nothing


def numbered(passages: list[Passage], shown: list[Passage] | None = None) -> str:
    """The passages as text for a model, each with its number in the whole list. shown: only these."""
    return "\n\n".join(f"[{n}] {_heading(p)}\n{p.text}" for n, p in enumerate(passages, 1)
                       if shown is None or p in shown)


def _heading(p: Passage) -> str:
    status = [describe_status(p) or "không rõ hiệu lực"] if p.doc_number else []
    return " | ".join([p.title, p.section, *status])


def evidence_of(draft: list[Sentence], passages: list[Passage]) -> dict[str, tuple[str, ...]]:
    return {s.text: tuple(passages[n - 1].evidence_id for n in s.claims) for s in draft}


def checked_draft(write: Write, question: str, passages: list[Passage], *, given: str = "",
                  also: Check | None = None) -> Checked:
    """In the last draft only the wrong sentences are left out; a remark that something is missing is never one of them.
    given: text besides the passages whose details a sentence may repeat. also: a check that only some passages need."""
    rejected: list[str] = []
    for _ in range(MAX_DRAFTS):
        draft = write(question, numbered(passages), rejected)
        answering = [s for s in draft.sentences if not says_what_is_missing(s.text)]
        wrong = {s: why for s in answering if (why := _problem(s, given, passages, also))}
        if not wrong:
            break
        rejected += [f"Câu “{s.text}” {why}" for s, why in wrong.items()]
    return Checked([s for s in answering if s not in wrong], rejected, _missing(draft, question, passages))


def _missing(draft: Draft, question: str, passages: list[Passage]) -> str | None:
    """In the words of the model only when they bring in no detail of their own."""
    said = draft.missing.strip().rstrip(".")
    if said and not not_written(said, passages, question):
        return f"Chưa trả lời được: {said}."
    remarked = any(says_what_is_missing(s.text) for s in draft.sentences)
    return "Nguồn tìm được chỉ trả lời một phần câu hỏi." if said or remarked else None


def _problem(sentence: Sentence, given: str, passages: list[Passage], also: Check | None) -> str | None:
    if not sentence.claims or not all(1 <= n <= len(passages) for n in sentence.claims):
        return "không trỏ tới đúng số thứ tự của đoạn văn bản."
    cited = [passages[n - 1] for n in sentence.claims]
    absent = [*not_written(sentence.text, cited, given), *agreements_not_in(sentence.text, cited),
              *denials_not_in(sentence.text, cited), *loosened_limits(sentence.text, cited),
              *shifts_not_in(sentence.text, cited, given),
              *(also(sentence.text, cited) if also else [])]
    return f"có chi tiết không nằm trong đoạn nó trỏ tới: {', '.join(absent)}." if absent else None
