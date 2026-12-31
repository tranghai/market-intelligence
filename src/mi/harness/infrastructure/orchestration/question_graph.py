"""A question from words to one reply, as a LangGraph graph. It runs whatever agents it is given, side by side:

    (understand) -> route -> agent --> join -> (fallback)
                          -> agent -->

Each agent is a graph of its own, so that none waits for a step of another."""
from __future__ import annotations

import operator
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import date
from typing import Annotated, Any, TypedDict

from langchain_core.callbacks import BaseCallbackHandler, UsageMetadataCallbackHandler
from langgraph.graph import END, START, StateGraph

from mi.harness.application.agent import Agent, Task
from mi.harness.application.ports import ModelUnavailable, QuestionReader
from mi.harness.application.reply import Reply, joined
from mi.harness.application.run_record import Step, stand_ins
from mi.harness.domain.follow_up import Turn, is_faithful
from mi.harness.infrastructure.orchestration.step_log import StepLog
from mi.harness.infrastructure.time_limit import within

LIMIT_S = 180                         # for one question


class AgentUpdate(TypedDict):
    replies: Annotated[dict[str, Reply], operator.or_]       # by the name of the agent


class State(AgentUpdate, total=False):
    question: str
    earlier: list[Turn]
    today: date
    understood: str
    parts: dict[str, str]             # the agents the question needs, each with its part of it
    left: Any                         # inside one agent: what its last step returned
    reply: Reply


class QuestionGraph:
    def __init__(self, reader: QuestionReader, agents: Mapping[str, Agent], fallback: Callable[[str], Reply] | None,
                 callbacks: list[BaseCallbackHandler], on_step: Callable[[str], None] | None = None):
        """agents: by name, in the order their replies are shown. fallback: asked about each part that the loaded data
        does not answer; None when the golden questions are checked."""
        self._reader, self._agents, self._fallback = reader, agents, fallback
        self._usage = UsageMetadataCallbackHandler()
        self._callbacks = [*callbacks, self._usage]
        self._log = StepLog(on_step)
        self._graph = self._whole()

    def _whole(self) -> Any:
        graph = StateGraph(State)
        for step in (self.understand, self.route):
            graph.add_node(step.__name__, self._log.timed(step.__name__, step))
        for name, agent in self._agents.items():
            graph.add_node(name, self._steps_of(name, agent))
            graph.add_edge(name, "join")
        graph.add_node("join", self.join, defer=True)      # runs once, after every agent has finished
        graph.add_conditional_edges(START, lambda state: "understand" if state["earlier"] else "route",
                                    ["understand", "route"])
        graph.add_edge("understand", "route")
        graph.add_conditional_edges("route", lambda state: list(state["parts"]) or ["join"], [*self._agents, "join"])
        if self._fallback:
            graph.add_node("fallback", self._log.timed(self._fallback.__name__, self.fallback))
            graph.add_conditional_edges("join", lambda state: "fallback" if state["reply"].not_loaded else END,
                                        ["fallback", END])
        return graph.compile()

    def _steps_of(self, name: str, agent: Agent) -> Any:
        graph = StateGraph(State, output_schema=AgentUpdate)
        names = [step.__name__ for step in agent.steps]
        for step, following in zip(agent.steps, [*names[1:], agent.again or END], strict=True):
            graph.add_node(step.__name__, self._log.timed(step.__name__, _with_task(name, step)))
            graph.add_conditional_edges(step.__name__, _unless_answered(name, following), [following, END])
        graph.add_edge(START, names[0])
        return graph.compile()

    def answer(self, question: str, today: date, earlier: list[Turn] | None = None, limit_s: float = LIMIT_S) -> Reply:
        """What is ready when the time is over, or when one agent fails, with a note on what is missing. Raises
        ModelUnavailable when nothing is."""
        ready: dict[str, Any] = {}
        replies: dict[str, Reply] = {}

        def run() -> None:
            for update in self._graph.stream({"question": question, "earlier": earlier or [], "today": today},
                                             {"callbacks": self._callbacks, "run_name": "question"},
                                             stream_mode="updates"):
                for changed in update.values():
                    ready.update(changed)
                    replies.update(changed.get("replies", {}))

        failure = within(limit_s, run)
        reply = ready.get("reply") or joined([replies[name] for name in self._agents if name in replies])
        if failure and not (isinstance(failure, ModelUnavailable) and (reply.lines or reply.notes)):
            raise failure
        missing = [f"Câu trả lời chưa đủ các phần: {failure}."] if failure else []
        swapped = [f"Model {preferred} không trả lời được; {model} làm thay."
                   for preferred, model in stand_ins(self.steps)]
        return replace(reply, notes=[*missing, *reply.notes, *swapped], understood=ready.get("understood"))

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
        question = state["question"]
        proposed = self._reader.route(question, state["today"])
        return {"parts": {name: self._agents[name].part_of(question, part) for name, part in proposed.items()}}

    def join(self, state: State) -> dict[str, Any]:
        if not state["parts"]:
            return {"reply": Reply([], [self._reader.out_of_scope], [])}
        return {"reply": joined([state["replies"][name] for name in self._agents if name in state["parts"]])}

    def fallback(self, state: State) -> dict[str, Any]:
        found = [self._fallback(state["parts"][name]) for name in self._agents
                 if name in state["parts"] and state["replies"][name].not_loaded]
        return {"reply": joined([state["reply"], *found])}


def _with_task(agent: str, step: Callable[[Task, Any], Any]) -> Callable[[State], dict[str, Any]]:
    def run(state: State) -> dict[str, Any]:
        done = step(Task(state["question"], state["parts"][agent], state["today"]), state.get("left"))
        return {"replies": {agent: done}} if isinstance(done, Reply) else {"left": done}
    return run


def _unless_answered(agent: str, following: str) -> Callable[[State], str]:
    return lambda state: END if agent in state["replies"] else following
