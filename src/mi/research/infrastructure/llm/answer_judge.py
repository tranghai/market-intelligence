"""A second model reads an answer next to the approved one."""
from __future__ import annotations

from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from mi.research.application.check_agent import GoldenQuestion, Verdict
from mi.research.infrastructure.llm.prompts import JUDGE
from mi.research.infrastructure.llm.question_model import ask, tag


class VerdictReply(BaseModel):
    reason: str                       # first, so that the verdict follows from it
    correct: bool


class LangChainJudge:
    def __init__(self, chat: ChatOpenAI):
        self._chat = chat

    def __call__(self, question: GoldenQuestion, answer: str) -> Verdict:
        parts = [tag("question", question.question), tag("approved", question.answer), tag("rules", question.rules),
                 tag("answer", answer)]
        reply = ask(self._chat, VerdictReply, JUDGE, "\n".join(parts))
        return Verdict(reply.correct, reply.reason)
