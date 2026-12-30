"""DocumentSpecialist as a LangChain agent: it may search again, a few times, and has no other tool. It cannot search
the web; it only writes about pages that code found there (WebWriter)."""
from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Literal

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from openai import OpenAIError
from pydantic import BaseModel

from mi.research.application.ports import ModelUnavailable
from mi.research.domain.claims import Sentence
from mi.research.infrastructure.llm.prompts import READ_DOCUMENTS, READ_WEB, SEARCH_MORE
from mi.research.infrastructure.llm.question_model import ask, tag
from mi.shared.domain.legal import AGREEMENTS

MAX_TURNS = 2                         # the first search is already made
MAX_SEARCHES = 3


class StatementReply(BaseModel):
    text: str
    passages: list[int]


class DocumentReply(BaseModel):
    answered: bool
    statements: list[StatementReply]


class LangChainDocumentSpecialist:
    def __init__(self, chat: ChatOpenAI):
        self._chat = chat

    def search_more(self, question: str, today: date, found: str, search: Callable[..., str], *,
                    not_enough: bool = False) -> None:
        @tool
        def search_documents(query: str, agreement: Literal[AGREEMENTS] | None = None,
                             as_of: date | None = None) -> str:
            """Tìm thêm đoạn văn bản về quy tắc xuất xứ. agreement: chỉ tìm trong một hiệp định.
            as_of: ngày cần xét hiệu lực, dạng YYYY-MM-DD, khi câu hỏi nói về một thời điểm khác hôm nay."""
            return tag("passages", search(query, agreement, as_of))

        agent = create_agent(self._chat, [search_documents], system_prompt=SEARCH_MORE, name="fta_specialist",
                             middleware=[ModelCallLimitMiddleware(run_limit=MAX_TURNS),
                                         ToolCallLimitMiddleware(run_limit=MAX_SEARCHES)])
        content = f"Hôm nay: {today}\n{tag('question', question)}\n{tag('passages', found)}"
        if not_enough:
            content += "\nCác đoạn trên không trả lời được câu hỏi. Hãy tìm thêm bằng câu tìm khác."
        try:
            agent.invoke({"messages": [("user", content)]})
        except OpenAIError as exc:
            raise ModelUnavailable(f"model {self._chat.model_name} không trả lời ({type(exc).__name__})") from exc

    def write(self, question: str, passages: str, problems: list[str]) -> list[Sentence]:
        return self._statements(READ_DOCUMENTS, question, tag("passages", passages), problems)

    def write_from_web(self, question: str, pages: str, problems: list[str]) -> list[Sentence]:
        return self._statements(READ_WEB, question, tag("web_pages", pages), problems)

    def _statements(self, instructions: str, question: str, passages: str, problems: list[str]) -> list[Sentence]:
        parts = [tag("question", question), passages]
        if problems:
            parts.append(tag("problems", "\n".join(problems)))
        reply = ask(self._chat, DocumentReply, instructions, "\n".join(parts))
        statements = reply.statements if reply.answered else []
        return [Sentence(s.text.replace("**", ""), tuple(s.passages)) for s in statements]
