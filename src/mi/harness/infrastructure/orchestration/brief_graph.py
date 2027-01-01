"""A topic from words to a brief, as a LangGraph graph:

    plan -> research -->
         -> research --> summarize
         -> ...

Only the outline tells how many questions there are, so each goes to a branch of its own while the graph runs (Send).
at_once limits how many run together; with 1 they run one after the other.

Every finished step is kept under the id of the brief, when there is a checkpointer. A brief that stopped goes on from
there, and one that is complete but for some questions asks only those again."""
from __future__ import annotations

import operator
from collections.abc import Callable
from datetime import UTC, date, datetime
from threading import Semaphore
from typing import Annotated, Any, TypedDict

from langchain_core.callbacks import BaseCallbackHandler, UsageMetadataCallbackHandler
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from mi.harness.application.brief import Brief, Outline, Section, SubQuestion, SummaryPoint
from mi.harness.application.ports import Editor, ModelUnavailable
from mi.harness.application.run_record import FinishedRun

Research = Callable[[str, date], FinishedRun]    # answers one question as of a day; what went wrong is in the run
Told = Callable[[str], None]


class UnknownBrief(LookupError):
    """Nothing is kept under this id."""


class State(TypedDict, total=False):
    topic: str
    today: date
    outline: Outline
    sections: Annotated[dict[int, Section], operator.or_]      # by their place in the outline
    summary: tuple[SummaryPoint, ...]


class Branch(TypedDict):
    """What one research step is given."""
    number: int
    part: SubQuestion
    today: date


class BriefGraph:
    """One brief."""

    def __init__(self, brief_id: str, editor: Editor, research: Research, callbacks: list[BaseCallbackHandler],
                 tell: Told, at_once: int, checkpointer: BaseCheckpointSaver | None = None):
        """tell: told in a few words how far the brief is."""
        self._editor, self._research, self._tell = editor, research, tell
        self._id, self._callbacks = brief_id, callbacks
        # Not max_concurrency: LangGraph saves a finished step under the same limit, so the saving would wait for the
        # questions still in the queue, and a program that is killed would lose answers it already had.
        self._places = Semaphore(at_once)
        self._config = {"run_name": "brief", "configurable": {"thread_id": brief_id}}
        graph = StateGraph(State)
        graph.add_node("plan", self._plan)
        graph.add_node("research", self._answer)
        graph.add_node("summarize", self._summarize, defer=True)         # once, after every branch
        graph.add_conditional_edges(START, lambda s: _unanswered(s) if "outline" in s else "plan",
                                    ["plan", "research", "summarize"])
        graph.add_conditional_edges("plan", _unanswered, ["research", "summarize"])
        graph.add_edge("research", "summarize")
        graph.add_edge("summarize", END)
        self._graph = graph.compile(checkpointer=checkpointer)

    def write(self, topic: str, today: date, outline: Outline | None = None) -> Brief:
        """outline: given when it is not to be made from the topic. Raises TopicRefused, and ModelUnavailable when
        there is no outline."""
        return self._run({"topic": topic, "today": today} | ({"outline": outline} if outline else {}))

    def resume(self) -> Brief:
        """Raises what write does, and UnknownBrief."""
        kept = self._graph.get_state(self._config)
        if not kept.values:
            raise UnknownBrief(self._id)
        return self._run(None if kept.next else {"topic": kept.values["topic"]})    # None: where it stopped

    def _run(self, given: dict[str, Any] | None) -> Brief:
        started, usage = datetime.now(UTC), UsageMetadataCallbackHandler()
        state = self._graph.invoke(given, {**self._config, "callbacks": [*self._callbacks, usage]})
        tokens = {model: (u["input_tokens"], u["output_tokens"]) for model, u in usage.usage_metadata.items()}
        return Brief(self._id, state["topic"], state["outline"], _in_order(state), state["summary"], tokens, started,
                     datetime.now(UTC))

    def _plan(self, state: State) -> dict[str, Any]:
        self._tell("lập dàn ý")
        outline = self._editor.outline(state["topic"], state["today"])
        for number, part in enumerate(outline.parts, 1):
            self._tell(f"câu {number}: {part.question}")
        return {"outline": outline}

    def _answer(self, branch: Branch) -> dict[str, Any]:
        with self._places:
            run = self._research(branch["part"].question, branch["today"])
        self._tell(f"{'xong' if run.reply else 'chưa trả lời được'} câu {branch['number']} ({run.seconds:.0f} giây)")
        return {"sections": {branch["number"]: Section(branch["part"].heading, run)}}

    def _summarize(self, state: State) -> dict[str, Any]:
        """A brief without a summary is still a brief."""
        self._tell("viết tóm tắt")
        try:
            return {"summary": self._editor.summary(state["topic"], _in_order(state))}
        except ModelUnavailable as exc:
            self._tell(f"không có tóm tắt: {exc}")
            return {"summary": ()}


def _unanswered(state: State) -> list[Send] | str:
    """A branch for each question that has no reply yet."""
    answered = {number for number, section in state.get("sections", {}).items() if section.run.reply}
    return [Send("research", Branch(number=number, part=part, today=state["today"]))
            for number, part in enumerate(state["outline"].parts, 1) if number not in answered] or "summarize"


def _in_order(state: State) -> tuple[Section, ...]:
    return tuple(section for _, section in sorted(state["sections"].items()))
