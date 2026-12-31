"""DocumentSpecialist as a LangChain agent: it may search again, a few times, and has no other tool."""
from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Literal

from langchain.agents import create_agent
from langchain.agents.middleware import ModelCallLimitMiddleware, ToolCallLimitMiddleware
from langchain_core.tools import tool

from mi.agents.evidence.domain.claims import Sentence
from mi.agents.evidence.infrastructure.passage_writer import write_about
from mi.agents.origin_rules.infrastructure.prompts import READ_DOCUMENTS, SEARCH_MORE
from mi.harness.infrastructure.llm.model_chain import ModelChain
from mi.harness.infrastructure.llm.structured_chat import tag
from mi.shared.domain.legal import AGREEMENTS

MAX_TURNS = 2                         # the first search is already made
MAX_SEARCHES = 3


class LangChainDocumentSpecialist:
    def __init__(self, models: ModelChain):
        self._models = models

    def search_more(self, question: str, today: date, found: str, search: Callable[..., str], *,
                    not_enough: bool = False) -> None:
        @tool
        def search_documents(query: str, agreement: Literal[AGREEMENTS] | None = None,
                             as_of: date | None = None) -> str:
            """Tìm thêm đoạn văn bản về quy tắc xuất xứ. agreement: chỉ tìm trong một hiệp định.
            as_of: ngày cần xét hiệu lực, dạng YYYY-MM-DD, khi câu hỏi nói về một thời điểm khác hôm nay."""
            return tag("passages", search(query, agreement, as_of))

        content = f"Hôm nay: {today}\n{tag('question', question)}\n{tag('passages', found)}"
        if not_enough:
            content += "\nCác đoạn trên không trả lời được câu hỏi. Hãy tìm thêm bằng câu tìm khác."
        limits = [ModelCallLimitMiddleware(run_limit=MAX_TURNS), ToolCallLimitMiddleware(run_limit=MAX_SEARCHES)]
        self._models.run(lambda chat: create_agent(
            chat, [search_documents], system_prompt=SEARCH_MORE, name="fta_specialist", middleware=limits,
        ).invoke({"messages": [("user", content)]}))

    def write(self, question: str, passages: str, problems: list[str]) -> list[Sentence]:
        return write_about(self._models, READ_DOCUMENTS, question, tag("passages", passages), problems)
