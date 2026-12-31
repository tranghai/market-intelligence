"""The agent for figures: plan -> read -> write -> check -> (write again)."""
from __future__ import annotations

from dataclasses import dataclass, replace

from mi.agents.evidence.domain.claims import Sentence
from mi.agents.figures.application.answer_from_figures import (
    plan_trade,
    problems,
    question_about_figures,
    read_trade,
)
from mi.agents.figures.application.ports import FiguresModel
from mi.agents.figures.application.trade_figures import Answer
from mi.agents.figures.domain.trade_question import NotLoaded, PlanRejected, Ranking, TradeQuestion
from mi.harness.application.agent import Agent, Task
from mi.harness.application.ports import GatewayTools
from mi.harness.application.reply import Reply

MAX_DRAFTS = 2


@dataclass(frozen=True)
class Drafting:
    answer: Answer
    draft: tuple[Sentence, ...] = ()
    drafts: int = 0
    problems: tuple[str, ...] = ()    # of the last draft
    rejected: tuple[str, ...] = ()    # of all drafts


def figures_agent(gateway: GatewayTools, model: FiguresModel) -> Agent:
    steps = _Steps(gateway, model)
    return Agent((steps.plan, steps.read, steps.write, steps.check), question_about_figures, again="write")


class _Steps:
    def __init__(self, gateway: GatewayTools, model: FiguresModel):
        self._gateway, self._model = gateway, model

    def plan(self, task: Task, _: None) -> list[TradeQuestion | Ranking] | Reply:
        try:
            return plan_trade(self._gateway, self._model, task)
        except PlanRejected as exc:
            return Reply([], [str(exc)], [], not_loaded=isinstance(exc, NotLoaded))

    def read(self, _: Task, to_read: list[TradeQuestion | Ranking]) -> Drafting | Reply:
        answer = read_trade(self._gateway, to_read)
        if not answer.claims:
            return Reply([], answer.notes, [], not_loaded=True)
        if answer.is_list:
            lines = answer.as_written()
            return Reply(list(lines), answer.notes, answer.sources, evidence=lines)
        return Drafting(answer)

    def write(self, task: Task, so_far: Drafting) -> Drafting:
        claims = [c.text for c in so_far.answer.claims]
        draft = self._model.write(task.question, claims, list(so_far.problems))
        return replace(so_far, draft=tuple(draft), drafts=so_far.drafts + 1)

    def check(self, _: Task, so_far: Drafting) -> Drafting | Reply:
        """The last draft that still has a problem gives way to the claims as code wrote them: nothing gets lost."""
        answer, draft = so_far.answer, list(so_far.draft)
        found = problems(draft, answer.claims)
        rejected = [*so_far.rejected, *found]
        if found and so_far.drafts < MAX_DRAFTS:
            return replace(so_far, problems=tuple(found), rejected=tuple(rejected))
        lines = answer.as_written() if found else answer.evidence_of(draft)
        return Reply(list(lines), answer.notes, answer.sources, rejected, evidence=lines)
