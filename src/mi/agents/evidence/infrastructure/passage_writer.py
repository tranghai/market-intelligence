"""Sentences a chat model writes about numbered passages."""
from __future__ import annotations

from pydantic import BaseModel

from mi.agents.evidence.domain.claims import Draft, Sentence
from mi.harness.infrastructure.llm.model_chain import ModelChain
from mi.harness.infrastructure.llm.structured_chat import ask, tag


class StatementReply(BaseModel):
    text: str
    passages: list[int]


class DocumentReply(BaseModel):
    statements: list[StatementReply]
    missing: str


def write_about(models: ModelChain, instructions: str, question: str, passages: str,
                problems: list[str]) -> Draft:
    """passages: between their tags. No sentences when they do not answer the question."""
    parts = [tag("question", question), passages]
    if problems:
        parts.append(tag("problems", "\n".join(problems)))
    reply = ask(models, DocumentReply, instructions, "\n".join(parts))
    sentences = (Sentence(s.text.replace("**", ""), tuple(s.passages)) for s in reply.statements)
    return Draft(tuple(sentences), reply.missing.replace("**", ""))
