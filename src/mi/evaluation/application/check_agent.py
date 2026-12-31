"""The golden questions put to the agent, each answer graded and kept for the cost and the RAGAS scores."""
from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from mi.evaluation.application.ports import Assistant
from mi.evaluation.domain.grading import Expected, Grade, grade
from mi.harness.application.ports import ModelUnavailable
from mi.harness.application.reply import Reply, shown
from mi.harness.application.run_record import Step


@dataclass(frozen=True)
class GoldenQuestion:
    id: str
    question: str
    answer: str                       # the approved one
    rules: str                        # what an answer must and must not say, in words, for the judge
    as_of: date
    expected: Expected


@dataclass(frozen=True)
class Verdict:
    """What a judge model thinks of an answer."""
    correct: bool
    reason: str


@dataclass(frozen=True)
class CheckedAnswer:
    id: str
    question: str
    reference: str
    shown: str
    lines: list[str]
    outcome: str
    missing: list[str]
    unwanted: list[str]
    seconds: float
    tokens: dict[str, tuple[int, int]]
    contexts: list[str] = field(default_factory=list)      # passages of legal texts the agent read
    judged_correct: bool | None = None                     # None: not judged
    judge_reason: str = ""


Judge = Callable[[GoldenQuestion, str], Verdict]


def check_agent(questions: list[GoldenQuestion], agent: Callable[[], AbstractContextManager[Assistant]],
                judge: Judge | None) -> Iterator[CheckedAnswer]:
    """One answer after another, as they come."""
    for q in questions:
        started = time.monotonic()
        with agent() as asked:
            try:
                reply, text = asked.answer(q.question, q.as_of), ""
            except ModelUnavailable as exc:
                reply, text = Reply([], [], []), str(exc)
            seconds = time.monotonic() - started
        text = text or shown(reply)
        graded = grade(text, q.expected, answered=bool(reply.lines)) if reply.lines or reply.notes else Grade("failed")
        verdict = _judged(judge, q, text) if judge and graded.outcome != "failed" else None
        yield CheckedAnswer(q.id, q.question, q.answer, text, reply.lines, graded.outcome, list(graded.missing),
                            list(graded.unwanted), round(seconds, 1), asked.tokens(), _contexts(asked.steps),
                            verdict.correct if verdict else None, verdict.reason if verdict else "")


def _judged(judge: Judge, q: GoldenQuestion, text: str) -> Verdict | None:
    """None when the judge does not answer: the grade by signs stands alone."""
    try:
        return judge(q, text)
    except ModelUnavailable:
        return None


def _contexts(steps: list[Step]) -> list[str]:
    return list(dict.fromkeys(text for s in steps for t in s.tools for text in t.passages))


def golden_question(raw: dict[str, Any], expected: dict[str, Any], today: date) -> GoldenQuestion:
    """From the YAML files. Questions about figures are asked today, those about texts on their own day."""
    rules = [f"Phải nêu: {'; '.join(raw['must_say'])}"] if raw.get("must_say") else []
    rules += [f"Không được: {'; '.join(raw['must_not'])}"] if raw.get("must_not") else []
    signs = Expected(tuple(expected.get("must", ())), tuple(expected.get("must_not", ())),
                     expected.get("refuses", False))
    return GoldenQuestion(raw["id"], raw["question"], raw["answer"], raw.get("evaluation") or "\n".join(rules),
                          raw.get("as_of") or today, signs)
