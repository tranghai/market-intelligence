"""QuestionReader on a chat model."""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel

from mi.agents.intake.infrastructure.prompts import RESTATE, ROUTE
from mi.harness.domain.follow_up import Turn
from mi.harness.infrastructure.llm.model_chain import ModelChain
from mi.harness.infrastructure.llm.structured_chat import ask, tag

OUT_OF_SCOPE = "Câu hỏi nằm ngoài phạm vi: hệ thống chỉ trả lời về xuất nhập khẩu và quy tắc xuất xứ của Việt Nam."

AGENTS = {"numbers": ["figures"], "documents": ["origin_rules"], "both": ["figures", "origin_rules"],
          "out_of_scope": []}


class QuestionReply(BaseModel):
    question: str


class RouteReply(BaseModel):
    route: Literal["numbers", "documents", "both", "out_of_scope"]
    about_figures: str
    about_texts: str


class LangChainQuestionReader:
    out_of_scope = OUT_OF_SCOPE

    def __init__(self, models: ModelChain):
        self._models = models

    def restate(self, question: str, earlier: list[Turn]) -> str:
        said = "\n".join(tag("turn", f"Hỏi: {t.question}\nĐáp: {t.answer}") for t in earlier)
        return ask(self._models, QuestionReply, RESTATE, f"{said}\n{tag('question', question)}").question

    def route(self, question: str, today: date) -> dict[str, str]:
        reply = ask(self._models, RouteReply, ROUTE, f"Hôm nay: {today}\n{tag('question', question)}")
        parts = {"figures": reply.about_figures, "origin_rules": reply.about_texts}
        return {agent: parts[agent] for agent in AGENTS[reply.route]}
