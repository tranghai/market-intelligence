"""QuestionModel on any server with the OpenAI chat API (NVIDIA NIM, OpenAI, Ollama), through LangChain."""
from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any, Literal

from langchain_core.exceptions import OutputParserException
from langchain_openai import ChatOpenAI
from openai import OpenAIError
from pydantic import BaseModel, ValidationError, create_model

from mi.research.application.ports import ModelUnavailable, Route, Routing
from mi.research.domain.claims import Sentence
from mi.research.domain.follow_up import Turn
from mi.research.domain.trade_question import Order, Owner, TradePlan
from mi.research.infrastructure.llm.prompts import PLAN, RESTATE, ROUTE, WRITE
from mi.research.infrastructure.time_limit import seconds_left
from mi.shared.infrastructure.llm.roles import LLMConfigError, RoleSettings

TIMEOUT_S = 90
MAX_TOKENS = 4096                     # reasoning counts too


class QuestionReply(BaseModel):
    question: str


class RouteReply(BaseModel):
    route: Route
    about_figures: str
    about_texts: str


class PlanReply(BaseModel):
    supported: bool
    flow: Literal["X", "M"]
    year: int
    months: int | None
    month: int | None
    against: int | None
    against_whole_year: bool
    rank: Literal["none", "markets", "goods"]
    order: Order
    top: int | None
    among: int | None
    owners: list[Owner]
    share: bool


class SentenceReply(BaseModel):
    text: str
    claims: list[int]


class AnswerReply(BaseModel):
    sentences: list[SentenceReply]


def chat_model(s: RoleSettings, *, think: bool) -> ChatOpenAI:
    """think: whether a NIM model reasons before it answers; other providers keep their own default."""
    if not s.base_url:
        raise LLMConfigError(f"provider {s.provider} is not connected to the agent yet; use nim, openai or ollama")
    if not s.api_key:
        raise LLMConfigError(f"{s.api_key_env} is empty in .env (needed for role {s.role} on {s.provider})")
    # OpenAI wants the new name of the limit, which LangChain sends; the other servers may only know the old one.
    # Its reasoning models also refuse a temperature; the others get 0, so that a question is read the same way twice.
    own: dict[str, Any] = ({"max_completion_tokens": MAX_TOKENS} if s.provider == "openai"
                           else {"temperature": 0, "extra_body": {"max_tokens": MAX_TOKENS}})
    if s.provider == "nim":
        own["extra_body"]["chat_template_kwargs"] = {"enable_thinking": think}
    return ChatOpenAI(model=s.model, api_key=s.api_key, base_url=s.base_url, timeout=TIMEOUT_S, max_retries=1, **own)


class LangChainQuestionModel:
    """careful reads the question into a plan; quick does the two steps that need no reasoning."""

    def __init__(self, careful: ChatOpenAI, quick: ChatOpenAI):
        self._careful, self._quick = careful, quick

    def restate(self, question: str, earlier: list[Turn]) -> str:
        said = "\n".join(tag("turn", f"Hỏi: {t.question}\nĐáp: {t.answer}") for t in earlier)
        return ask(self._quick, QuestionReply, RESTATE, f"{said}\n{tag('question', question)}").question

    def route(self, question: str, today: date) -> Routing:
        reply = ask(self._quick, RouteReply, ROUTE, f"Hôm nay: {today}\n{tag('question', question)}")
        return Routing(reply.route, reply.about_figures, reply.about_texts)

    def plan_trade(self, question: str, commodities: Mapping[str, str], partners: Mapping[str, str],
                   today: date) -> TradePlan | None:
        offered = "\n".join(tag(name, "\n".join(f"{code}: {text}" for code, text in codes.items()))
                            for name, codes in (("commodities", commodities), ("partners", partners)))
        # The schema itself lists the codes, so the server cannot return another one.
        schema = create_model("PlanReply", __base__=PlanReply, commodities=(list[Literal[tuple(commodities)]], ...),
                              partners=(list[Literal[tuple(partners)]], ...))
        plan = ask(self._careful, schema, PLAN, f"Hôm nay: {today}\n{offered}\n{tag('question', question)}")
        if not plan.supported:
            return None
        return TradePlan(plan.flow, tuple(plan.commodities), tuple(plan.partners), plan.year, plan.against, plan.months,
                         plan.month, plan.against_whole_year, tuple(plan.owners), plan.share, plan.rank, plan.order,
                         plan.top, plan.among)

    def write(self, question: str, claims: list[str], problems: list[str]) -> list[Sentence]:
        numbered = "\n".join(f"{n}. {claim}" for n, claim in enumerate(claims, 1))
        parts = [tag("question", question), tag("claims", numbered)]
        if problems:
            parts.append(tag("problems", "\n".join(problems)))
        reply = ask(self._quick, AnswerReply, WRITE, "\n".join(parts))
        return [Sentence(s.text, tuple(s.claims)) for s in reply.sentences]


def ask[Reply: BaseModel](chat: ChatOpenAI, schema: type[Reply], instructions: str, content: str) -> Reply:
    """A reply in the form of schema. A reply in another form is asked for once more, with the error."""
    messages = [("system", instructions), ("user", content)]
    structured = chat.with_structured_output(schema, method="json_schema", strict=True)
    for _ in range(2):
        try:
            if (reply := structured.invoke(messages, timeout=seconds_left(TIMEOUT_S))) is not None:
                return reply
        except (ValidationError, OutputParserException) as exc:
            messages = [*messages, ("user", f"Câu trả lời trước sai mẫu JSON: {str(exc)[:500]}")]
        except OpenAIError as exc:
            raise ModelUnavailable(f"model {chat.model_name} không trả lời ({type(exc).__name__})") from exc
    raise ModelUnavailable(f"model {chat.model_name} trả lời sai mẫu hai lần")


def tag(name: str, text: str) -> str:
    """The text between tags it cannot close itself."""
    return f"<{name}>\n{text.replace('<', '‹').replace('>', '›')}\n</{name}>"
