"""Sentences a chat model writes about numbered passages."""
from __future__ import annotations

from pydantic import BaseModel

from mi.agents.evidence.domain.claims import Sentence
from mi.harness.infrastructure.llm.model_chain import ModelChain
from mi.harness.infrastructure.llm.structured_chat import ask, tag


class StatementReply(BaseModel):
    text: str
    passages: list[int]


class DocumentReply(BaseModel):
    answered: bool
    statements: list[StatementReply]


def write_about(models: ModelChain, instructions: str, question: str, passages: str,
                problems: list[str]) -> list[Sentence]:
    """passages: between their tags. Empty when they do not answer the question."""
    parts = [tag("question", question), passages]
    if problems:
        parts.append(tag("problems", "\n".join(problems)))
    reply = ask(models, DocumentReply, instructions, "\n".join(parts))
    statements = reply.statements if reply.answered else []
    return [Sentence(s.text.replace("**", ""), tuple(s.passages)) for s in statements]
