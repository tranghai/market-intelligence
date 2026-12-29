"""The order of the steps, as a LangGraph graph. Two specialists, side by side when a question needs both:

    route -> plan -> read -> write -> check -> (write once more) -> join      figures: fixed steps
          -> documents ----------------------------------------> join         texts: an agent that may search again
                                                                join -> web   only when a part has no loaded answer

What each step decides is in mi.research.application; this module only connects them."""
from __future__ import annotations

from datetime import date
from typing import Any, TypedDict

from langchain_core.callbacks import BaseCallbackHandler, UsageMetadataCallbackHandler
from langgraph.graph import END, START, StateGraph

from mi.research.application.answer_from_documents import answer_from_documents, question_about_texts
from mi.research.application.answer_from_web import answer_from_web
from mi.research.application.answer_question import plan_trade, problems, question_about_figures, read_trade
from mi.research.application.ports import DocumentSpecialist, GatewayTools, QuestionModel, Route, WebWriter
from mi.research.application.reply import Reply, joined
from mi.research.application.trade_figures import Answer
from mi.research.domain.claims import Sentence
from mi.research.domain.trade_question import NotLoaded, PlanRejected, Ranking, TradeQuestion
from mi.research.infrastructure.tracing import TracedTools

MAX_DRAFTS = 2
OUT_OF_SCOPE = "Câu hỏi nằm ngoài phạm vi: hệ thống chỉ trả lời về xuất nhập khẩu và quy tắc xuất xứ của Việt Nam."
SPECIALISTS = {"numbers": ["plan"], "documents": ["documents"], "both": ["plan", "documents"], "out_of_scope": ["join"]}


class State(TypedDict, total=False):
    question: str
    today: date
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


class QuestionGraph:
    def __init__(self, gateway: GatewayTools, model: QuestionModel, specialist: DocumentSpecialist,
                 web_writer: WebWriter | None, callbacks: list[BaseCallbackHandler]):
        """web_writer: None keeps the web out, for example when the golden questions are checked."""
        self._gateway, self._model, self._specialist = TracedTools(gateway), model, specialist
        self._web_writer = web_writer
        self._usage = UsageMetadataCallbackHandler()
        self._callbacks = [*callbacks, self._usage]
        graph = StateGraph(State)
        for step in (self.route, self.plan, self.read, self.write, self.check, self.documents):
            graph.add_node(step.__name__, step)
        graph.add_node("join", self.join, defer=True)      # runs once, after every specialist has finished
        graph.add_edge(START, "route")
        graph.add_conditional_edges("route", lambda state: SPECIALISTS[state["route"]], ["plan", "documents", "join"])
        for step, following in (("plan", "read"), ("read", "write"), ("check", "write")):
            graph.add_conditional_edges(step, _unless_answered(following), [following, "join"])
        graph.add_edge("write", "check")
        graph.add_edge("documents", "join")
        graph.add_node("web", self.web)
        graph.add_conditional_edges("join", self._after_join, ["web", END])
        graph.add_edge("web", END)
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
        routing = self._model.route(state["question"], state["today"])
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
            return {"from_figures": Reply([c.text for c in answer.claims], answer.notes, answer.sources)}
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
        lines = [c.text for c in answer.claims] if found else [s.text for s in state["draft"]]
        return {"from_figures": Reply(lines, answer.notes, answer.sources, rejected)}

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
    return lambda state: "join" if "from_figures" in state else following
