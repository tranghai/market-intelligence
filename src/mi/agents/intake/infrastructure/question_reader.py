"""QuestionReader on a chat model."""
from __future__ import annotations

from datetime import date
from typing import Literal

from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from mi.agents.intake.infrastructure.prompts import RESTATE, ROUTE
from mi.harness.domain.follow_up import Turn
from mi.harness.infrastructure.llm.structured_chat import ask, tag

OUT_OF_SCOPE = "Câu hỏi nằm ngoài phạm vi: hệ thống chỉ trả lời về xuất nhập khẩu và quy tắc xuất xứ của Việt Nam."

AGENTS = {"numbers": ["trade"], "documents": ["origin_rules"], "both": ["trade", "origin_rules"], "out_of_scope": []}


class QuestionReply(BaseModel):
    question: str


class RouteReply(BaseModel):
    route: Literal["numbers", "documents", "both", "out_of_scope"]
    about_figures: str
    about_texts: str


class LangChainQuestionReader:
    out_of_scope = OUT_OF_SCOPE

    def __init__(self, chat: ChatOpenAI):
        self._chat = chat

    def restate(self, question: str, earlier: list[Turn]) -> str:
        said = "\n".join(tag("turn", f"Hỏi: {t.question}\nĐáp: {t.answer}") for t in earlier)
        return ask(self._chat, QuestionReply, RESTATE, f"{said}\n{tag('question', question)}").question

    def route(self, question: str, today: date) -> dict[str, str]:
        reply = ask(self._chat, RouteReply, ROUTE, f"Hôm nay: {today}\n{tag('question', question)}")
        parts = {"trade": reply.about_figures, "origin_rules": reply.about_texts}
        return {agent: parts[agent] for agent in AGENTS[reply.route]}
