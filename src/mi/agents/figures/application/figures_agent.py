"""The agent for figures of every industry: plan -> read -> write -> check -> (write again).

Foreign trade has tables of its own, from which code calculates and a model writes. The other industries are published
figures, which code shows as they are. One question may need both."""
from __future__ import annotations

from dataclasses import dataclass, replace

from mi.agents.evidence.domain.claims import Sentence
from mi.agents.figures.application.answer_from_figures import (
    about,
    joined,
    plan_sectors,
    plan_trade,
    problems,
    question_about_figures,
    read_trade,
)
from mi.agents.figures.application.ports import FiguresModel
from mi.agents.figures.application.sector_figures import read_sectors
from mi.agents.figures.application.trade_figures import Answer
from mi.agents.figures.domain.sector_question import SectorQuestion
from mi.agents.figures.domain.trade_question import NotLoaded, PlanRejected, Ranking, TradeQuestion
from mi.harness.application.agent import Agent, Task
from mi.harness.application.ports import GatewayTools
from mi.harness.application.reply import Reply

MAX_DRAFTS = 2
TRADE = "EXPORT"                      # the label of foreign trade in config/agents/figures.yaml


@dataclass(frozen=True)
class ToRead:
    trade: list[TradeQuestion | Ranking]
    sectors: SectorQuestion | None
    notes: list[str]                  # on the part that cannot be read


@dataclass(frozen=True)
class Drafting:
    trade: Answer                     # what the model writes from
    sectors: Answer                   # shown as it is
    draft: tuple[Sentence, ...] = ()
    drafts: int = 0
    problems: tuple[str, ...] = ()    # of the last draft
    rejected: tuple[str, ...] = ()    # of all drafts

    def reply(self, trade: dict[str, tuple[str, ...]], rejected: list[str]) -> Reply:
        """trade: the statements about foreign trade, each with its evidence."""
        both, lines = joined([self.trade, self.sectors]), trade | self.sectors.as_written()
        return Reply(list(lines), both.notes, both.sources, rejected, evidence=lines, not_loaded=not lines,
                     caveats=self.sectors.caveats(), partial=both.partial)


def figures_agent(gateway: GatewayTools, model: FiguresModel) -> Agent:
    steps = _Steps(gateway, model)
    return Agent((steps.plan, steps.read, steps.write, steps.check), question_about_figures, again="write")


class _Steps:
    def __init__(self, gateway: GatewayTools, model: FiguresModel):
        self._gateway, self._model = gateway, model

    def plan(self, task: Task, _: None) -> ToRead | Reply:
        """What to read of each industry the question is about. One that cannot be read does not stop the others."""
        sectors = [label for label in task.labels if label != TRADE]
        trade, asked, refusals = [], None, []
        try:
            if TRADE in task.labels or not sectors:
                trade = plan_trade(self._gateway, self._model, replace(task, part=about(task, [TRADE])))
        except PlanRejected as exc:
            refusals.append(exc)
        try:
            if sectors:
                asked = plan_sectors(self._gateway, self._model, task, sectors)
        except PlanRejected as exc:
            refusals.append(exc)
        notes = [str(exc) for exc in refusals]
        if trade or asked:
            return ToRead(trade, asked, notes)
        return Reply([], notes, [], not_loaded=any(isinstance(exc, NotLoaded) for exc in refusals))

    def read(self, task: Task, to_read: ToRead) -> Drafting | Reply:
        trade = read_trade(self._gateway, to_read.trade)
        sectors = (read_sectors(self._gateway, to_read.sectors, task.today.year) if to_read.sectors
                   else Answer([], [], []))
        so_far = Drafting(trade, replace(sectors, notes=[*sectors.notes, *to_read.notes],
                                          partial=sectors.partial or bool(to_read.notes)))
        return so_far.reply(trade.as_written(), []) if trade.is_list or not trade.claims else so_far

    def write(self, task: Task, so_far: Drafting) -> Drafting:
        claims = [c.text for c in so_far.trade.claims]
        question = about(task, [TRADE]) if len(task.labels) > 1 else task.question
        draft = self._model.write(question, claims, list(so_far.problems))
        return replace(so_far, draft=tuple(draft), drafts=so_far.drafts + 1)

    def check(self, _: Task, so_far: Drafting) -> Drafting | Reply:
        """The last draft that still has a problem gives way to the claims as code wrote them: nothing gets lost."""
        answer, draft = so_far.trade, list(so_far.draft)
        found = problems(draft, answer.claims)
        rejected = [*so_far.rejected, *found]
        if found and so_far.drafts < MAX_DRAFTS:
            return replace(so_far, problems=tuple(found), rejected=tuple(rejected))
        return so_far.reply(answer.as_written() if found else answer.evidence_of(draft), rejected)
