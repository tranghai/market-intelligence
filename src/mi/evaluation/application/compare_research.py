"""How long the questions of a brief take side by side and one by one: the same questions, several times each way.
Inside one question nothing differs: its agents run side by side both ways."""
from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from statistics import median

from mi.harness.application.brief import Brief, Outline

Write = Callable[[str, Outline, int], Brief]     # topic, questions, how many of them at once


@dataclass(frozen=True)
class Timing:
    topic: str
    at_once: int
    seconds: float                    # from the first question to the last answer, without the summary
    answered: int
    tokens: int
    refused: int                      # calls that the model server turned away: too many requests
    stood_in: int                     # calls that another model answered


def compare(topics: Mapping[str, Outline], rounds: int, at_once: int, write: Write) -> Iterator[Timing]:
    """One timing after another, as they come. Every other round begins with the other way, so that neither always runs
    on a server that the one before has tired."""
    for number in range(rounds):
        for topic, outline in topics.items():
            for ways in ((1, at_once) if number % 2 == 0 else (at_once, 1)):
                yield _timing(write(topic, outline, ways), ways)


def _timing(brief: Brief, at_once: int) -> Timing:
    runs = [s.run for s in brief.sections]
    seconds = (max(r.finished_at for r in runs) - min(r.started_at for r in runs)).total_seconds()
    calls = [use for r in runs for step in r.steps for use in step.models]
    refused = sum("RateLimit" in (c.error or "") for c in calls)
    stood_in = sum(bool(c.instead_of and not c.error) for c in calls)
    return Timing(brief.topic, at_once, seconds, brief.answered, brief.tokens_in_all, refused, stood_in)


@dataclass(frozen=True)
class Verdict:
    topic: str
    one_by_one: float                 # seconds, the middle of all rounds
    side_by_side: float
    same_answers: bool                # as many questions answered in every round

    @property
    def is_faster(self) -> bool:
        return self.side_by_side < self.one_by_one


def verdicts(timings: Sequence[Timing]) -> list[Verdict]:
    found = []
    for topic in dict.fromkeys(t.topic for t in timings):
        mine = [t for t in timings if t.topic == topic]
        alone, together = ([t.seconds for t in mine if (t.at_once == 1) is one] for one in (True, False))
        found.append(Verdict(topic, median(alone), median(together), len({t.answered for t in mine}) == 1))
    return found
