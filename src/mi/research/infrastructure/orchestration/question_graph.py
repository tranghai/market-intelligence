"""The order of the steps, as a LangGraph graph: a model reads and writes, code fetches, calculates and checks.

    route -> plan -> read -> write -> check -> (write once more) -> done

What each step decides is in mi.research.application; this module only connects them."""
from __future__ import annotations

from datetime import date
from typing import Any, TypedDict

from langchain_core.callbacks import BaseCallbackHandler, UsageMetadataCallbackHandler
from langgraph.graph import END, START, StateGraph

from mi.research.application.answer_question import Reply, plan_trade, problems, read_trade
from mi.research.application.compare_trade import Answer
from mi.research.application.ports import GatewayTools, QuestionModel, Route
from mi.research.domain.claims import Sentence
from mi.research.domain.trade_question import PlanRejected, TradeQuestion
from mi.research.infrastructure.tracing import TracedTools

MAX_DRAFTS = 2
NO_DOCUMENTS = "Phần quy tắc xuất xứ và văn bản chưa được nối vào agent."
OUT_OF_SCOPE = "Câu hỏi nằm ngoài phạm vi: hệ thống chỉ trả lời về xuất nhập khẩu và quy tắc xuất xứ của Việt Nam."


class State(TypedDict, total=False):
    question: str
    today: date
    route: Route
    to_read: list[TradeQuestion]
    answer: Answer
    draft: list[Sentence]
    drafts: int
    problems: list[str]
    reply: Reply


class QuestionGraph:
    def __init__(self, gateway: GatewayTools, model: QuestionModel, callbacks: list[BaseCallbackHandler]):
        self._gateway, self._model = TracedTools(gateway), model
        self._usage = UsageMetadataCallbackHandler()
        self._callbacks = [*callbacks, self._usage]
        graph = StateGraph(State)
        for step in (self.route, self.plan, self.read, self.write, self.check):
            graph.add_node(step.__name__, step)
        graph.add_edge(START, "route")
        graph.add_edge("write", "check")
        for step in ("route", "plan", "read", "check"):
            graph.add_conditional_edges(step, _done_or(_NEXT[step]), [_NEXT[step], END])
        self._graph = graph.compile()

    def answer(self, question: str, today: date) -> Reply:
        """Raises ModelUnavailable."""
        end = self._graph.invoke({"question": question, "today": today},
                                 {"callbacks": self._callbacks, "run_name": "question"})
        return end["reply"]

    def tokens(self) -> dict[str, tuple[int, int]]:
        """Tokens read and written by each model so far."""
        return {model: (u["input_tokens"], u["output_tokens"]) for model, u in self._usage.usage_metadata.items()}

    def route(self, state: State) -> dict[str, Any]:
        route = self._model.route(state["question"], state["today"])
        refusal = {"documents": NO_DOCUMENTS, "out_of_scope": OUT_OF_SCOPE}.get(route)
        return {"route": route} | ({"reply": Reply([], [refusal], [])} if refusal else {})

    def plan(self, state: State) -> dict[str, Any]:
        try:
            return {"to_read": plan_trade(self._gateway, self._model, state["question"], state["today"])}
        except PlanRejected as exc:
            return {"reply": Reply([], [str(exc)], [])}

    def read(self, state: State) -> dict[str, Any]:
        answer = read_trade(self._gateway, state["to_read"])
        if state["route"] == "both":
            answer.notes.append(NO_DOCUMENTS)
        return {"answer": answer, "drafts": 0} | ({} if answer.claims else {"reply": Reply([], answer.notes, [])})

    def write(self, state: State) -> dict[str, Any]:
        claims = [c.text for c in state["answer"].claims]
        return {"draft": self._model.write(state["question"], claims, state.get("problems", [])),
                "drafts": state["drafts"] + 1}

    def check(self, state: State) -> dict[str, Any]:
        """The last draft that still has a problem gives way to the claims as code wrote them: nothing gets lost."""
        answer, found = state["answer"], problems(state["draft"], state["answer"].claims)
        if found and state["drafts"] < MAX_DRAFTS:
            return {"problems": found}
        lines = [c.text for c in answer.claims] if found else [s.text for s in state["draft"]]
        return {"problems": found, "reply": Reply(lines, answer.notes, answer.sources)}


_NEXT = {"route": "plan", "plan": "read", "read": "write", "check": "write"}


def _done_or(step: str) -> Any:
    return lambda state: END if "reply" in state else step
