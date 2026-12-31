"""QuestionReader on a chat model."""
from __future__ import annotations

from datetime import date

from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from mi.agents.intake.application.ports import Route, Routing
from mi.agents.intake.infrastructure.prompts import RESTATE, ROUTE
from mi.harness.domain.follow_up import Turn
from mi.harness.infrastructure.llm.structured_chat import ask, tag


class QuestionReply(BaseModel):
    question: str


class RouteReply(BaseModel):
    route: Route
    about_figures: str
    about_texts: str


class LangChainQuestionReader:
    def __init__(self, chat: ChatOpenAI):
        self._chat = chat

    def restate(self, question: str, earlier: list[Turn]) -> str:
        said = "\n".join(tag("turn", f"Hỏi: {t.question}\nĐáp: {t.answer}") for t in earlier)
        return ask(self._chat, QuestionReply, RESTATE, f"{said}\n{tag('question', question)}").question

    def route(self, question: str, today: date) -> Routing:
        reply = ask(self._chat, RouteReply, ROUTE, f"Hôm nay: {today}\n{tag('question', question)}")
        return Routing(reply.route, reply.about_figures, reply.about_texts)
