"""QuestionModel on any server with the OpenAI chat API (NVIDIA NIM, OpenAI, Ollama), through LangChain.

Every reply must follow a schema. A reply that does not is asked for once more, with the error."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any, Literal, TypeVar

from langchain_core.exceptions import OutputParserException
from langchain_openai import ChatOpenAI
from openai import OpenAIError
from pydantic import BaseModel, ValidationError

from mi.research.application.ports import ModelUnavailable, Route
from mi.research.domain.claims import Sentence
from mi.research.domain.trade_question import TradePlan
from mi.research.infrastructure.llm.prompts import PLAN, ROUTE, WRITE
from mi.shared.infrastructure.llm.roles import LLMConfigError, RoleSettings

TIMEOUT_S = 90
MAX_TOKENS = 4096                     # reasoning counts too


class RouteReply(BaseModel):
    route: Route


class PlanReply(BaseModel):
    supported: bool
    flow: Literal["X", "M"]
    commodities: list[str]
    partners: list[str]
    year: int
    months: int | None
    against: int | None


class SentenceReply(BaseModel):
    text: str
    claims: list[int]


class AnswerReply(BaseModel):
    sentences: list[SentenceReply]


Reply = TypeVar("Reply", bound=BaseModel)


def chat_model(s: RoleSettings) -> ChatOpenAI:
    if not s.base_url:
        raise LLMConfigError(f"provider {s.provider} is not connected to the agent yet; use nim, openai or ollama")
    if not s.api_key:
        raise LLMConfigError(f"{s.api_key_env} is empty in .env (needed for role {s.role} on {s.provider})")
    # OpenAI wants the new name of the limit, which LangChain sends; the other servers may only know the old one.
    limit: dict[str, Any] = ({"max_completion_tokens": MAX_TOKENS} if s.provider == "openai"
                             else {"extra_body": {"max_tokens": MAX_TOKENS}})
    return ChatOpenAI(model=s.model, api_key=s.api_key, base_url=s.base_url, timeout=TIMEOUT_S, max_retries=1, **limit)


class LangChainQuestionModel:
    def __init__(self, chat: ChatOpenAI):
        self._chat = chat

    def route(self, question: str) -> Route:
        return self._ask(RouteReply, ROUTE, _tag("question", question)).route

    def plan_trade(self, question: str, commodities: Mapping[str, str], partners: Mapping[str, str],
                   today: date) -> TradePlan | None:
        codes = "\n".join(f"{code}: {name}" for code, name in (commodities | partners).items())
        plan = self._ask(PlanReply, PLAN, f"Hôm nay: {today}\n{_tag('codes', codes)}\n{_tag('question', question)}")
        if not plan.supported:
            return None
        return TradePlan(plan.flow, tuple(plan.commodities), tuple(plan.partners), plan.year, plan.against, plan.months)

    def write(self, question: str, claims: list[str], problems: list[str]) -> list[Sentence]:
        numbered = "\n".join(f"{n}. {claim}" for n, claim in enumerate(claims, 1))
        parts = [_tag("question", question), _tag("claims", numbered)]
        if problems:
            parts.append(_tag("problems", "\n".join(problems)))
        return [Sentence(s.text, tuple(s.claims)) for s in self._ask(AnswerReply, WRITE, "\n".join(parts)).sentences]

    def _ask(self, schema: type[Reply], instructions: str, content: str) -> Reply:
        messages = [("system", instructions), ("user", content)]
        structured = self._chat.with_structured_output(schema, method="json_schema", strict=True)
        for _ in range(2):
            try:
                if (reply := structured.invoke(messages)) is not None:
                    return reply
            except (ValidationError, OutputParserException) as exc:
                messages = [*messages, ("user", f"Câu trả lời trước sai mẫu JSON: {str(exc)[:500]}")]
            except OpenAIError as exc:
                raise ModelUnavailable(f"model {self._chat.model_name} không trả lời ({type(exc).__name__})") from exc
        raise ModelUnavailable(f"model {self._chat.model_name} trả lời sai mẫu hai lần")


def _tag(name: str, text: str) -> str:
    """The text between tags it cannot close itself."""
    return f"<{name}>\n{text.replace('<', '‹').replace('>', '›')}\n</{name}>"
