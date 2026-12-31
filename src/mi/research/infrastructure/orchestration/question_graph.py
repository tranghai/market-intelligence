"""The order of the steps, as a LangGraph graph. Two specialists, side by side when a question needs both:

    (understand) -> route -> figures ----> join              figures: plan -> read -> write -> check -> (write again)
                          -> documents --> join              texts: an agent that may search again
                                           join -> web       only when a part has no loaded answer

figures is a graph of its own, so that neither specialist waits for a step of the other. What each step decides is in
the agents; this module only connects them."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import date
from typing import Any, TypedDict

from langchain_core.callbacks import BaseCallbackHandler, UsageMetadataCallbackHandler
from langgraph.graph import END, START, StateGraph

from mi.agents.evidence.domain.claims import Sentence
from mi.agents.intake.application.ports import QuestionReader, Route
from mi.agents.official_web.application.answer_from_web import answer_from_web
from mi.agents.official_web.application.ports import WebWriter
from mi.agents.origin_rules.application.answer_from_documents import answer_from_documents, question_about_texts
from mi.agents.origin_rules.application.ports import DocumentSpecialist
from mi.agents.trade.application.answer_from_figures import (
    plan_trade,
    problems,
    question_about_figures,
    read_trade,
)
from mi.agents.trade.application.ports import TradeModel
from mi.agents.trade.application.trade_figures import Answer
from mi.agents.trade.domain.trade_question import NotLoaded, PlanRejected, Ranking, TradeQuestion
from mi.harness.application.ports import GatewayTools, ModelUnavailable
from mi.harness.application.reply import Reply, joined
from mi.harness.application.run_record import Step
from mi.harness.domain.follow_up import Turn, is_faithful
from mi.harness.infrastructure.orchestration.step_log import LoggedTools, StepLog
from mi.harness.infrastructure.time_limit import within
from mi.harness.infrastructure.tracing import TracedTools

LIMIT_S = 180                         # for one question
MAX_DRAFTS = 2
OUT_OF_SCOPE = "Câu hỏi nằm ngoài phạm vi: hệ thống chỉ trả lời về xuất nhập khẩu và quy tắc xuất xứ của Việt Nam."
SPECIALISTS = {"numbers": ["figures"], "documents": ["documents"], "both": ["figures", "documents"],
               "out_of_scope": ["join"]}


class State(TypedDict, total=False):
    question: str
    earlier: list[Turn]
    today: date
    understood: str
    route: Route
    about_figures: str
    about_texts: str
    to_read: list[TradeQuestion | Ranking]
    answer: Answer
    draft: list[Sentence]
    drafts: int
    problems: list[str]
    rejected: list[str]
    from_figures: Reply
    from_texts: Reply
    reply: Reply


class FiguresUpdate(TypedDict):
    from_figures: Reply


class QuestionGraph:
    def __init__(self, gateway: GatewayTools, reader: QuestionReader, model: TradeModel,
                 specialist: DocumentSpecialist, web_writer: WebWriter | None, callbacks: list[BaseCallbackHandler],
                 on_step: Callable[[str], None] | None = None):
        """web_writer: None keeps the web out, for example when the golden questions are checked."""
        self._gateway, self._reader = LoggedTools(TracedTools(gateway)), reader
        self._model, self._specialist, self._web_writer = model, specialist, web_writer
        self._usage = UsageMetadataCallbackHandler()
        self._callbacks = [*callbacks, self._usage]
        self._log = StepLog(on_step)
        self._graph = self._whole()

    def _whole(self) -> Any:
        graph = StateGraph(State)
        for step in (self.understand, self.route, self.documents, self.web):
            graph.add_node(step.__name__, self._log.timed(step))
        graph.add_node("figures", self._figures())
        graph.add_node("join", self.join, defer=True)      # runs once, after every specialist has finished
        graph.add_conditional_edges(START, lambda state: "understand" if state["earlier"] else "route",
                                    ["understand", "route"])
        graph.add_edge("understand", "route")
        graph.add_conditional_edges("route", lambda state: SPECIALISTS[state["route"]],
                                    ["figures", "documents", "join"])
        graph.add_edge("figures", "join")
        graph.add_edge("documents", "join")
        graph.add_conditional_edges("join", self._after_join, ["web", END])
        graph.add_edge("web", END)
        return graph.compile()

    def _figures(self) -> Any:
        graph = StateGraph(State, output_schema=FiguresUpdate)
        for step in (self.plan, self.read, self.write, self.check):
            graph.add_node(step.__name__, self._log.timed(step))
        graph.add_edge(START, "plan")
        for step, following in (("plan", "read"), ("read", "write"), ("check", "write")):
            graph.add_conditional_edges(step, _unless_answered(following), [following, END])
        graph.add_edge("write", "check")
        return graph.compile()

    def answer(self, question: str, today: date, earlier: list[Turn] | None = None, limit_s: float = LIMIT_S) -> Reply:
        """What is ready when the time is over, or when one specialist fails, with a note on what is missing. Raises
        ModelUnavailable when nothing is."""
        ready: dict[str, Any] = {}

        def run() -> None:
            for update in self._graph.stream({"question": question, "earlier": earlier or [], "today": today},
                                             {"callbacks": self._callbacks, "run_name": "question"},
                                             stream_mode="updates"):
                for changed in update.values():
                    ready.update(changed)

        failure = within(limit_s, run)
        reply = ready.get("reply") or joined([ready[p] for p in ("from_figures", "from_texts") if p in ready])
        if failure is None:
            return replace(reply, understood=ready.get("understood"))
        if not isinstance(failure, ModelUnavailable) or not (reply.lines or reply.notes):
            raise failure
        return replace(reply, notes=[f"Câu trả lời chưa đủ các phần: {failure}.", *reply.notes],
                       understood=ready.get("understood"))

    @property
    def steps(self) -> list[Step]:
        """The steps so far, in the order they began."""
        return self._log.steps

    def tokens(self) -> dict[str, tuple[int, int]]:
        """Tokens read and written by each model so far."""
        return {model: (u["input_tokens"], u["output_tokens"]) for model, u in self._usage.usage_metadata.items()}

    def understand(self, state: State) -> dict[str, Any]:
        """The question so that it can be read alone; as it was typed when the model adds or loses a number."""
        alone = self._reader.restate(state["question"], state["earlier"])
        question = alone if is_faithful(alone, state["question"], state["earlier"]) else state["question"]
        return {"question": question, "understood": question}

    def route(self, state: State) -> dict[str, Any]:
        routing = self._reader.route(state["question"], state["today"])
        return {"route": routing.route, "about_figures": routing.about_figures,
                "about_texts": routing.about_texts}

    def plan(self, state: State) -> dict[str, Any]:
        try:
            return {"to_read": plan_trade(self._gateway, self._model, state["question"], state["today"],
                                          state["about_figures"])}
        except PlanRejected as exc:
            return {"from_figures": Reply([], [str(exc)], [], not_loaded=isinstance(exc, NotLoaded))}

    def read(self, state: State) -> dict[str, Any]:
        answer = read_trade(self._gateway, state["to_read"])
        if not answer.claims:
            return {"from_figures": Reply([], answer.notes, [], not_loaded=True)}
        if answer.is_list:
            lines = answer.as_written()
            return {"from_figures": Reply(list(lines), answer.notes, answer.sources, evidence=lines)}
        return {"answer": answer, "drafts": 0, "problems": [], "rejected": []}

    def write(self, state: State) -> dict[str, Any]:
        claims = [c.text for c in state["answer"].claims]
        return {"draft": self._model.write(state["question"], claims, state["problems"]), "drafts": state["drafts"] + 1}

    def check(self, state: State) -> dict[str, Any]:
        """The last draft that still has a problem gives way to the claims as code wrote them: nothing gets lost."""
        answer, found = state["answer"], problems(state["draft"], state["answer"].claims)
        rejected = state["rejected"] + found
        if found and state["drafts"] < MAX_DRAFTS:
            return {"problems": found, "rejected": rejected}
        lines = answer.as_written() if found else answer.evidence_of(state["draft"])
        return {"from_figures": Reply(list(lines), answer.notes, answer.sources, rejected, evidence=lines)}

    def documents(self, state: State) -> dict[str, Any]:
        return {"from_texts": answer_from_documents(self._gateway, self._specialist, state["question"],
                                                    state["today"], state["about_texts"])}

    def join(self, state: State) -> dict[str, Any]:
        found = [state[part] for part in ("from_figures", "from_texts") if part in state]
        return {"reply": joined(found) if found else Reply([], [OUT_OF_SCOPE], [])}

    def _after_join(self, state: State) -> str:
        return "web" if self._web_writer and state["reply"].not_loaded else END

    def web(self, state: State) -> dict[str, Any]:
        """One search for each part of the question that the loaded data does not answer: two at most."""
        question = state["question"]
        parts = {"from_figures": question_about_figures(question, state["about_figures"]),
                 "from_texts": question_about_texts(question, state["about_texts"])}
        found = [answer_from_web(self._gateway, self._web_writer, part) for specialist, part in parts.items()
                 if specialist in state and state[specialist].not_loaded]
        return {"reply": joined([state["reply"], *found])}


def _unless_answered(following: str) -> Any:
    return lambda state: END if "from_figures" in state else following
